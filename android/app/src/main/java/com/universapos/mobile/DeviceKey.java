package com.universapos.mobile;

import android.os.Build;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyInfo;
import android.security.keystore.KeyProperties;
import android.util.Base64;

import org.json.JSONObject;

import java.math.BigInteger;
import java.security.KeyFactory;
import java.security.KeyPairGenerator;
import java.security.KeyStore;
import java.security.PrivateKey;
import java.security.interfaces.ECPublicKey;
import java.security.spec.ECGenParameterSpec;

/**
 * This phone's identity for its shop computer: an EC P-256 key made inside the Android Keystore (in the secure hardware when
 * the phone has it). The private key cannot be read out of the phone. The shop computer issues a certificate for it when the
 * phone pairs, and the key signs the TLS handshakes with that computer.
 */
final class DeviceKey {
    static final String ALIAS = "universapos-shop-device";

    private DeviceKey() {}

    private static KeyStore store() throws Exception {
        KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
        ks.load(null);
        return ks;
    }

    static boolean exists() {
        try { return store().containsAlias(ALIAS); } catch (Exception e) { return false; }
    }

    static void delete() {
        try { store().deleteEntry(ALIAS); } catch (Exception ignored) { }
    }

    /** A fresh key (any earlier one is deleted: a new pairing is a new identity). */
    static void create() throws Exception {
        delete();
        try {
            generate(true);
        } catch (Exception strongBoxMissing) {
            generate(false);
        }
    }

    private static void generate(boolean strongBox) throws Exception {
        if (strongBox && Build.VERSION.SDK_INT < Build.VERSION_CODES.P) throw new StrongBoxUnavailableExceptionCompat();
        KeyGenParameterSpec.Builder spec = new KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_SIGN)
                .setAlgorithmParameterSpec(new ECGenParameterSpec("secp256r1"))
                // NONE and the SHA-2 family: WebView's TLS stack asks for whichever its handshake needs.
                .setDigests(KeyProperties.DIGEST_NONE, KeyProperties.DIGEST_SHA256, KeyProperties.DIGEST_SHA384, KeyProperties.DIGEST_SHA512);
        if (strongBox && Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) spec.setIsStrongBoxBacked(true);
        KeyPairGenerator generator = KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore");
        generator.initialize(spec.build());
        generator.generateKeyPair();
    }

    private static final class StrongBoxUnavailableExceptionCompat extends Exception { }

    static PrivateKey privateKey() throws Exception {
        return (PrivateKey) store().getKey(ALIAS, null);
    }

    static ECPublicKey publicKey() throws Exception {
        return (ECPublicKey) store().getCertificate(ALIAS).getPublicKey();
    }

    /** "strongbox", "tee" or "software": reported to the shop server, which shows it in the device list. */
    static String protection() {
        try {
            PrivateKey key = privateKey();
            KeyInfo info = KeyFactory.getInstance(key.getAlgorithm(), "AndroidKeyStore").getKeySpec(key, KeyInfo.class);
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                int level = info.getSecurityLevel();
                if (level == KeyProperties.SECURITY_LEVEL_STRONGBOX) return "strongbox";
                if (level == KeyProperties.SECURITY_LEVEL_TRUSTED_ENVIRONMENT) return "tee";
                return "software";
            }
            //noinspection deprecation
            return info.isInsideSecureHardware() ? "tee" : "software";
        } catch (Exception e) {
            return "unverified";
        }
    }

    static String b64u(byte[] data) {
        return Base64.encodeToString(data, Base64.URL_SAFE | Base64.NO_WRAP | Base64.NO_PADDING);
    }

    private static byte[] fixed32(BigInteger n) {
        byte[] raw = n.toByteArray();
        byte[] out = new byte[32];
        int copy = Math.min(raw.length, 32);
        System.arraycopy(raw, raw.length - copy, out, 32 - copy, copy);
        return out;
    }

    static JSONObject jwk() throws Exception {
        ECPublicKey key = publicKey();
        JSONObject jwk = new JSONObject();
        jwk.put("kty", "EC");
        jwk.put("crv", "P-256");
        jwk.put("x", b64u(fixed32(key.getW().getAffineX())));
        jwk.put("y", b64u(fixed32(key.getW().getAffineY())));
        return jwk;
    }
}
