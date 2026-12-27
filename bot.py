
import os
import re
import zipfile
import shutil
import logging
import subprocess
from pathlib import Path

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

TOKEN = os.environ.get("BOT_TOKEN")
WORK = Path("build_workspace")
MAX_ZIP_SIZE = 20 * 1024 * 1024
MAX_FILES = 500
MAX_UNPACKED = 100 * 1024 * 1024


def safe_extract(zip_path, destination):
    destination = destination.resolve()
    total = 0

    with zipfile.ZipFile(zip_path) as archive:
        entries = archive.infolist()

        if len(entries) > MAX_FILES:
            raise ValueError("Too many files in ZIP.")

        for item in entries:
            target = (destination / item.filename).resolve()

            if not target.is_relative_to(destination):
                raise ValueError("Unsafe ZIP path.")

            if item.file_size > MAX_UNPACKED:
                raise ValueError("File too large.")

            total += item.file_size
            if total > MAX_UNPACKED:
                raise ValueError("ZIP is too large after extraction.")

            if item.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(item) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)


def find_html_root(folder):
    candidates = list(folder.rglob("index.html"))
    if not candidates:
        raise ValueError("index.html was not found in your ZIP.")

    return candidates[0].parent


def create_android_project(site, project):
    app = project / "app"
    assets = app / "src/main/assets/site"
    java = app / "src/main/java/com/fahim/htmlapp"

    assets.mkdir(parents=True, exist_ok=True)
    java.mkdir(parents=True, exist_ok=True)

    shutil.copytree(site, assets, dirs_exist_ok=True)

    (project / "settings.gradle").write_text("""
pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}
dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        mavenCentral()
    }
}
rootProject.name = 'FahimHTMLApp'
include ':app'
""")

    (project / "build.gradle").write_text("""
plugins {
    id 'com.android.application' version '8.7.3' apply false
}
""")

    (project / "gradle.properties").write_text("""
org.gradle.jvmargs=-Xmx2g -Dfile.encoding=UTF-8
android.useAndroidX=true
""")

    (app / "build.gradle").write_text("""
plugins {
    id 'com.android.application'
}

android {
    namespace 'com.fahim.htmlapp'
    compileSdk 35

    defaultConfig {
        applicationId 'com.fahim.htmlapp'
        minSdk 23
        targetSdk 35
        versionCode 1
        versionName '1.0'
    }
}
""")

    manifest = app / "src/main/AndroidManifest.xml"
    manifest.write_text("""<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android">
    <uses-permission android:name="android.permission.INTERNET"/>
    <application
        android:theme="@android:style/Theme.Material.Light.NoActionBar"
        android:label="Fahim Web App"
        android:usesCleartextTraffic="false">
        <activity
            android:name=".MainActivity"
            android:exported="true">
            <intent-filter>
                <action android:name="android.intent.action.MAIN"/>
                <category android:name="android.intent.category.LAUNCHER"/>
            </intent-filter>
        </activity>
    </application>
</manifest>
""")

    activity = java / "MainActivity.java"
    activity.write_text("""
package com.fahim.htmlapp;

import android.app.Activity;
import android.os.Bundle;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.webkit.WebSettings;

public class MainActivity extends Activity {
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        WebView web = new WebView(this);
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(true);
        settings.setAllowContentAccess(false);

        web.setWebViewClient(new WebViewClient());
        web.loadUrl("file:///android_asset/site/index.html");

        setContentView(web);
    }
}
""")

    return app


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Welcome to Fahim HTML to APK Bot!\n\n"
        "Send your website as a ZIP file containing index.html.\n"
        "I will build an Android APK for you."
    )


async def receive_zip(update: Update, context: ContextTypes.DEFAULT_TYPE):
    document = update.message.document

    if not document.file_name.lower().endswith(".zip"):
        await update.message.reply_text("Please send a ZIP file.")
        return

    if document.file_size > MAX_ZIP_SIZE:
        await update.message.reply_text("ZIP must be smaller than 20 MB.")
        return

    status = await update.message.reply_text(
        "ZIP received! Preparing your Android app..."
    )

    try:
        shutil.rmtree(WORK, ignore_errors=True)
        WORK.mkdir()

        zip_path = WORK / "website.zip"
        file = await document.get_file()
        await file.download_to_drive(zip_path)

        extracted = WORK / "website"
        extracted.mkdir()

        safe_extract(zip_path, extracted)
        site = find_html_root(extracted)

        project = WORK / "android"
        app = create_android_project(site, project)

        await status.edit_text(
            "HTML project prepared. Building APK now..."
        )

        result = subprocess.run(
            ["gradle", "--no-daemon", "assembleDebug"],
            cwd=project,
            capture_output=True,
            text=True,
            timeout=600
        )

        if result.returncode != 0:
            log.error(result.stderr[-5000:])
            raise RuntimeError("Gradle APK build failed.")

        apk = app / "build/outputs/apk/debug/app-debug.apk"

        if not apk.exists():
            raise RuntimeError("APK output was not found.")

        await update.message.reply_document(
            document=apk,
            filename="Fahim-HTML-App.apk",
            caption="Your Android APK is ready!"
        )

        await status.edit_text("APK build completed successfully!")

    except subprocess.TimeoutExpired:
        await status.edit_text("Build timed out. Please try again.")
    except Exception as error:
        log.exception("Build failed")
        await status.edit_text(
            "Build failed: " + str(error)[:800]
        )
    finally:
        shutil.rmtree(WORK, ignore_errors=True)


def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN secret is missing.")

    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(
        MessageHandler(filters.Document.ALL, receive_zip)
    )
    app.run_polling()


if __name__ == "__main__":
    main()
