// Global TV adaptation, modified 2026-11-26; upstream Apache-2.0 license retained.
import java.util.Properties

plugins {
    id("com.android.application")
    jacoco
    id("org.jetbrains.kotlin.android")
}

// ---- release 签名配置（读取工程根目录 keystore.properties）----
val keystorePropsFile = rootProject.file("keystore.properties")
val keystoreProps = Properties().apply {
    if (keystorePropsFile.exists()) {
        keystorePropsFile.inputStream().use { load(it) }
    }
}
val hasReleaseSigning = keystorePropsFile.exists() &&
        keystoreProps.getProperty("storeFile") != null

android {
    namespace = "com.opentv.player"
    compileSdk = 34

    defaultConfig {
        applicationId = "local.sony.globaltv"
        minSdk = 29
        targetSdk = 34
        versionCode = 6
        versionName = "1.4.0"
        // Android 4.4（API 19）及以下不支持原生多 dex，方法数 >65536 时必须开启 multidex
        multiDexEnabled = true
        vectorDrawables { useSupportLibrary = true }

    }

    signingConfigs {
        create("release") {
            if (hasReleaseSigning) {
                storeFile = rootProject.file(keystoreProps.getProperty("storeFile"))
                storePassword = keystoreProps.getProperty("storePassword")
                keyAlias = keystoreProps.getProperty("keyAlias")
                keyPassword = keystoreProps.getProperty("keyPassword")
            }
            // 使用 V1 + V2 双签名，兼容老旧电视盒子的安装校验
            enableV1Signing = true
            enableV2Signing = true
            enableV3Signing = true
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            signingConfig = if (hasReleaseSigning) signingConfigs.getByName("release") else null
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
        }
        debug {
            applicationIdSuffix = ".debug"
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }

    packaging {
        resources.excludes += setOf(
            "META-INF/*.kotlin_module",
            "META-INF/DEPENDENCIES",
            "META-INF/LICENSE*"
        )
    }

    lint {
        // release 打包不阻塞在 lint 静态检查上（可另行执行 gradle lint 单独检查）
        checkReleaseBuilds = false
        abortOnError = true
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.12.0")
    implementation("androidx.appcompat:appcompat:1.6.1")
    implementation("androidx.recyclerview:recyclerview:1.3.2")
    // API 19 支持：4.4 及以下需 multidex 才能加载超过 65536 个方法

    implementation("androidx.constraintlayout:constraintlayout:2.1.4")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.8.1")

    // 播放内核：Media3 / ExoPlayer（含 HLS）
    implementation("androidx.media3:media3-exoplayer:1.4.1")
    implementation("androidx.media3:media3-exoplayer-hls:1.4.1")
    implementation("androidx.media3:media3-exoplayer-dash:1.4.1")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20240303")
    implementation("androidx.media3:media3-ui:1.4.1")

    // Baseline Profile 运行时安装器（配合 src/main/baseline-prof.txt，加速冷启动）
    implementation("androidx.profileinstaller:profileinstaller:1.3.1")
}


jacoco { toolVersion = "0.8.12" }
tasks.register<JacocoReport>("healthPolicyCoverage") {
    dependsOn("testDebugUnitTest")
    executionData(file("$buildDir/jacoco/testDebugUnitTest.exec"))
    classDirectories.setFrom(fileTree("$buildDir/tmp/kotlin-classes/debug") { include("**/HealthPolicy.class", "**/ProbeGate.class", "**/ProbeBudget.class", "**/ProbeSniff.class", "**/StreamPreflight.class") })
    sourceDirectories.setFrom(files("src/main/java"))
    reports { xml.required.set(true); html.required.set(true) }
}
