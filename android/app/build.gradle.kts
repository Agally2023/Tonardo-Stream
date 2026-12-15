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
        versionCode = 13
        versionName = "2.12"
        ndk { abiFilters += listOf("arm64-v8a", "armeabi-v7a") }
        // The emulator that tests the app in GitHub needs its own build of the tools.
        if (project.hasProperty("emulator")) ndk { abiFilters += "x86_64" }
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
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
    androidTestImplementation("androidx.test:core:1.6.1")
    androidTestImplementation("androidx.test:runner:1.6.2")
    androidTestImplementation("androidx.test.ext:junit:1.2.1")
    val downloader = "0.18.1"
    implementation("androidx.webkit:webkit:1.11.0")
    implementation("io.github.junkfood02.youtubedl-android:library:$downloader")
    implementation("io.github.junkfood02.youtubedl-android:ffmpeg:$downloader")
    implementation("io.github.junkfood02.youtubedl-android:aria2c:$downloader")
}
