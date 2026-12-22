// JobHunt Agent for Android: a native WebView shell around the SAME Python backend (via Chaquopy)
// and the SAME React UI as the desktop app. Everything runs on the device.
plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

val appVersion = providers.gradleProperty("appVersion").getOrElse("0.2.0")
val appVersionCode = providers.gradleProperty("appVersionCode").getOrElse("2").toInt()

android {
    namespace = "app.jobhunt.agent"
    compileSdk = 36

    defaultConfig {
        applicationId = "app.jobhunt.agent"
        minSdk = 24
        targetSdk = 36
        versionCode = appVersionCode
        versionName = appVersion
        ndk { abiFilters += listOf("arm64-v8a", "x86_64") }  // phones (arm64) + emulators/ChromeOS (x86_64)
    }

    // Release signing comes from environment variables (GitHub Actions secrets); never from the repo.
    val ksPath = System.getenv("ANDROID_KEYSTORE_PATH")
    signingConfigs {
        if (ksPath != null) {
            create("release") {
                storeFile = file(ksPath)
                storePassword = System.getenv("ANDROID_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("ANDROID_KEY_ALIAS")
                keyPassword = System.getenv("ANDROID_KEY_PASSWORD")
            }
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = false
            if (ksPath != null) signingConfig = signingConfigs.getByName("release")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    packaging { resources.excludes += "/META-INF/{AL2.0,LGPL2.1}" }
}

kotlin { jvmToolchain(17) }

// Copy the shared backend package (incl. the built React UI in jobagent/static) into the Python source set.
val syncPython by tasks.registering(Sync::class) {
    from("../../backend/jobagent") {
        exclude("**/__pycache__/**", "**/*.pyc")
    }
    into(layout.buildDirectory.dir("generated/python/jobagent"))
}
tasks.named("preBuild") { dependsOn(syncPython) }
tasks.matching { it.name.contains("Python", ignoreCase = true) && it.name != "syncPython" }.configureEach { dependsOn(syncPython) }

chaquopy {
    defaultConfig {
        version = "3.13"
        System.getenv("CHAQUOPY_BUILD_PYTHON")?.let { buildPython(it) }
        // Android-compatible dependency set: pydantic v1 is pure Python (pydantic-core has no Android build);
        // rapidfuzz is replaced by jobagent.util.fuzz's pure-Python fallback; keyring/pywebview aren't needed.
        pip {
            install("fastapi==0.115.14")
            install("pydantic>=1.10.27,<2")
            install("uvicorn==0.38.0")
            install("httpx>=0.27,<0.29")
            install("python-multipart>=0.0.9")
            install("pypdf>=4.2")
            install("python-docx>=1.1")
            install("lxml==5.3.0")
            install("beautifulsoup4>=4.12")
            install("platformdirs>=4.2")
        }
        // Packages that need real files on disk (static UI files, schema.sql, CA bundle).
        extractPackages("jobagent", "certifi")
    }
    sourceSets {
        getByName("main") { srcDir("build/generated/python") }
    }
}

dependencies {
    implementation("androidx.activity:activity-ktx:1.11.0")
    implementation("androidx.core:core-ktx:1.17.0")
}
