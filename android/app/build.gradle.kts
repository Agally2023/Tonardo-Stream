plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.tornadostream.app"
    compileSdk = 34
    defaultConfig {
        applicationId = "com.tornadostream.app"
        minSdk = 29 // Android 10: saving to Downloads needs no storage permission
        targetSdk = 34
        versionCode = 2
        versionName = "2.0"
        ndk { abiFilters += listOf("arm64-v8a", "armeabi-v7a") }
    }
    // The download tools are run as programs, so they must be unpacked on install.
    packaging { jniLibs.useLegacyPackaging = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}

dependencies {
    val downloader = "0.18.1"
    implementation("io.github.junkfood02.youtubedl-android:library:$downloader")
    implementation("io.github.junkfood02.youtubedl-android:ffmpeg:$downloader")
    implementation("io.github.junkfood02.youtubedl-android:aria2c:$downloader")
}
