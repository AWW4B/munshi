# Universal POS System for Android

The phone's window onto the shop computer. It stores a key, a certificate and the computer's addresses; no shop data.

```
npm install
npx cap sync android
cd android && ./gradlew assembleDebug
```

Needs JDK 21 and the Android SDK. The APK is `android/app/build/outputs/apk/debug/app-debug.apk`.
Development against a local relay: `./gradlew assembleDebug -Prelay=ws://10.0.2.2:8700/cloud/v1/relay`.
Pair it from the desktop app: Phones, choose a user, Show pairing code.
