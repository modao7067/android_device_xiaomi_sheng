#!/usr/bin/env bash
# Build the standalone diagnostic in a new output directory. No product or device operation.
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
rom=$(cd "$src/../../../../../../.." && pwd)
out=$(realpath -m "${1:?provide a new isolated output directory}")
mkdir "$out"; cd "$out"; mkdir classes dex
sdk=$rom/prebuilts/sdk/current/public/android.jar
jdk=$rom/prebuilts/jdk/jdk21/linux-x86/bin
tools=$rom/prebuilts/sdk/tools/linux
"$tools/bin/aapt2" link -I "$sdk" --manifest "$src/AndroidManifest.xml" -o base.apk
"$jdk/javac" --release 17 -cp "$sdk" -d classes "$src/RouteProbe.java"
"$jdk/jar" cf classes.jar -C classes .
"$jdk/java" -cp "$rom/prebuilts/r8/r8.jar" com.android.tools.r8.D8 --lib "$sdk" --min-api 36 --output dex classes.jar
(cd dex && zip -q ../base.apk classes.dex)
"$tools/bin/zipalign" -f 4 base.apk aligned.apk
# Disposable diagnostic identity; the package has no permissions or shared UID.
"$jdk/keytool" -genkeypair -keystore probe.p12 -storepass changeit -keyalg RSA -alias probe -dname CN=ShengRouteProbe -validity 30 >/dev/null
"$jdk/java" -jar "$tools/lib/apksigner.jar" sign --ks probe.p12 --ks-pass pass:changeit --out ShengRouteProbe.apk aligned.apk
"$jdk/java" -jar "$tools/lib/apksigner.jar" verify --verbose ShengRouteProbe.apk
sha256sum ShengRouteProbe.apk
