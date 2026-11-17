package pk.munshi.mobile;

import android.os.Build;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyInfo;
import android.security.keystore.KeyProperties;
import android.util.Base64;

import org.json.JSONObject;

import java.math.BigInteger;
import java.nio.charset.StandardCharsets;
import java.security.KeyFactory;
import java.security.KeyPairGenerator;
import java.security.KeyStore;
import java.security.MessageDigest;
import java.security.PrivateKey;
import java.security.Signature;
import java.security.interfaces.ECPublicKey;
import java.security.spec.ECGenParameterSpec;
import java.util.UUID;

/**
 * This phone's identity for its shop computer: an EC P-256 key made inside the Android Keystore (in the secure hardware when the phone
 * has it). The private key cannot be read out of the phone, by Munshi or anyone else. It signs the pairing request (a compact JWS the
 * shop server verifies, see cloud/munshi_cloud/devices/auth.py) and, once the phone is approved, the TLS handshakes with the shop server.
 */
final class DeviceKey {
    static final String ALIAS = "munshi-shop-device";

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

    /** RFC 7638 thumbprint: the shop server looks the device up by it. */
    static String thumbprint() throws Exception {
        JSONObject jwk = jwk();
        String canonical = "{\"crv\":\"P-256\",\"kty\":\"EC\",\"x\":\"" + jwk.getString("x") + "\",\"y\":\"" + jwk.getString("y") + "\"}";
        return b64u(MessageDigest.getInstance("SHA-256").digest(canonical.getBytes(StandardCharsets.UTF_8)));
    }

    static String sha256b64u(byte[] data) throws Exception {
        return b64u(MessageDigest.getInstance("SHA-256").digest(data));
    }

    /**
     * The per-request proof (claims htm, htu, iat, jti, bh). With embedKey the public key travels in the header: only for the
     * pairing claim, when the server does not know this key yet. Otherwise the header names the key by its thumbprint.
     */
    static String proof(String method, String pathAndQuery, byte[] body, boolean embedKey) throws Exception {
        JSONObject header = new JSONObject();
        header.put("alg", "ES256");
        header.put("typ", "munshi-proof");
        if (embedKey) header.put("jwk", jwk()); else header.put("kid", thumbprint());
        JSONObject claims = new JSONObject();
        claims.put("htm", method);
        claims.put("htu", pathAndQuery);
        claims.put("iat", System.currentTimeMillis() / 1000L);
        claims.put("jti", UUID.randomUUID().toString().replace("-", ""));
        claims.put("bh", sha256b64u(body));
        String input = b64u(header.toString().getBytes(StandardCharsets.UTF_8)) + "." + b64u(claims.toString().getBytes(StandardCharsets.UTF_8));
        Signature signer = Signature.getInstance("SHA256withECDSA");
        signer.initSign(privateKey());
        signer.update(input.getBytes(StandardCharsets.US_ASCII));
        return input + "." + b64u(derToRaw(signer.sign()));
    }

    /** ASN.1 DER ECDSA signature to the 64-byte r||s form JWS uses. */
    static byte[] derToRaw(byte[] der) {
        int offset = 2;
        if ((der[1] & 0xff) == 0x81) offset = 3;
        int rLen = der[offset + 1];
        byte[] r = new byte[rLen];
        System.arraycopy(der, offset + 2, r, 0, rLen);
        int sStart = offset + 2 + rLen;
        int sLen = der[sStart + 1];
        byte[] s = new byte[sLen];
        System.arraycopy(der, sStart + 2, s, 0, sLen);
        byte[] out = new byte[64];
        byte[] rf = fixed32(new BigInteger(1, r));
        byte[] sf = fixed32(new BigInteger(1, s));
        System.arraycopy(rf, 0, out, 0, 32);
        System.arraycopy(sf, 0, out, 32, 32);
        return out;
    }
}
