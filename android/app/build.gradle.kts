import java.util.Properties
import javax.inject.Inject

plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

// The key that signs releases is never in git: see README.md. Without it, releases are signed with the test key of
// this computer. Those install on a phone, but not over a real release.
val signing = Properties().apply {
    val file = rootProject.file("keystore.properties")
    if (file.exists()) file.inputStream().use { load(it) }
}

// Only the 64- and 32-bit ARM processors of phones, unless the build is for a virtual phone on a computer: -Pcomputer
val processors = if (providers.gradleProperty("computer").isPresent) listOf("x86_64") else listOf("arm64-v8a", "armeabi-v7a")

android {
    namespace = "io.github.uzairjones.zeroklip"
    compileSdk {
        version = release(37) { minorApiLevel = 2 }
    }

    defaultConfig {
        applicationId = "io.github.uzairjones.zeroklip"
        minSdk = 24
        targetSdk = 36
        versionCode = 1
        versionName = "1.0.0"
        ndk { abiFilters += processors }
    }

    signingConfigs {
        if (!signing.isEmpty) {
            create("release") {
                storeFile = file(signing.getProperty("storeFile"))
                storePassword = signing.getProperty("storePassword")
                keyAlias = signing.getProperty("keyAlias")
                keyPassword = signing.getProperty("storePassword")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            signingConfig = signingConfigs.findByName("release") ?: signingConfigs.getByName("debug")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures { buildConfig = true }

    lint { disable += listOf("OldTargetApi", "ChromeOsAbiSupport", "AndroidGradlePluginVersion") }     // tested up to Android 16, and made for phones
}

// ---------------------------------------------------------------- the engine: backend/, as it is

// The database migrations are read as files, so they go along as one and are unpacked on the phone
val migrations = tasks.register<Zip>("migrations") {
    from("../../backend") {
        include("alembic.ini", "migrations/**")
        exclude("**/__pycache__/**")
    }
    archiveFileName = "migrations.zip"
    destinationDirectory = layout.buildDirectory.dir("migrations")
    isPreserveFileTimestamps = false
    isReproducibleFileOrder = true
}

val engine = tasks.register<Sync>("engine") {
    from("../../backend") {
        include("zeroklip/**")
        exclude("**/__pycache__/**", "zeroklip/cli.py", "zeroklip/desktop.html")
    }
    from("src/main/python") { exclude("**/__pycache__/**") }
    from(migrations)
    into(layout.buildDirectory.dir("generated/python"))
    duplicatesStrategy = DuplicatesStrategy.FAIL
}

/** Lines such as name==1.2.3, without the checksum that wheels.py already looked at. */
fun pinned(file: File) = file.readLines().filter { "==" in it && !it.startsWith("#") }.map { it.substringBefore(" ").trim() }

val packages = pinned(rootDir.resolve("requirements.txt")) + pinned(rootDir.resolve("../backend/requirements.txt")).filter { it.startsWith("pydantic_core==") || it.startsWith("bcrypt==") }

chaquopy {
    defaultConfig {
        version = "3.11"        // the newest that also runs on 32-bit phones
        pip {
            // Everything was put in wheels/ and checked by wheels.py: nothing is fetched here
            options("--no-index", "--no-deps", "--find-links", rootDir.resolve("wheels").path)
            packages.forEach { install(it) }
        }
    }
    sourceSets {
        getByName("main") { setSrcDirs(listOf(layout.buildDirectory.dir("generated/python"))) }
    }
}
tasks.matching { it.name.startsWith("merge") && it.name.endsWith("PythonSources") }.configureEach { dependsOn(engine) }

// ---------------------------------------------------------------- the pages: frontend/, built with npm run android

abstract class PagesTask @Inject constructor(private val system: FileSystemOperations) : DefaultTask() {
    @get:InputDirectory @get:PathSensitive(PathSensitivity.RELATIVE) abstract val own: DirectoryProperty
    @get:InputFiles @get:PathSensitive(PathSensitivity.RELATIVE) abstract val built: ConfigurableFileCollection
    @get:InputFiles @get:PathSensitive(PathSensitivity.NAME_ONLY) abstract val licences: ConfigurableFileCollection
    @get:OutputDirectory abstract val folder: DirectoryProperty

    @TaskAction
    fun copy() {
        if (built.asFileTree.none { it.name == "index.html" }) throw GradleException("The pages are missing. Run this first, in the folder frontend: npm ci, then npm run android")
        system.sync {
            into(folder)
            from(own) { into("web") }
            from(built) {
                into("web")
                exclude("**/*.woff", "licences.txt")        // every web view that is new enough reads woff2
            }
            from(built) {
                into("web")
                include("assets/space-grotesk-latin-700-normal-*.woff2")
                eachFile { path = "web/space-grotesk.woff2" }
                includeEmptyDirs = false
            }
            from(licences) { into("licences") }
        }
    }
}

val pages = tasks.register<PagesTask>("pages") {
    own = layout.projectDirectory.dir("src/main/pages")
    built.from(rootDir.resolve("pages"))
    licences.from(rootDir.resolve("NOTICE"), rootDir.resolve("wheels/licences-engine.txt"), rootDir.resolve("pages/licences.txt"))
}
androidComponents { onVariants { it.sources.assets?.addGeneratedSourceDirectory(pages, PagesTask::folder) } }

dependencies { implementation("androidx.webkit:webkit:1.18.0") }
