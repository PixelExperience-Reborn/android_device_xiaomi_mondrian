# SPDX-FileCopyrightText: PixelExperience-Reborn
# SPDX-License-Identifier: Apache-2.0
#
# Hardware key attestation check of pe_gms_diag.sh, run with app_process.
# It asks KeyMint (through keystore2 and the AndroidKeyStore provider) for an
# attested EC key, prints the certificate chain (subjects, issuers, SHA-256 of
# each public key, the KeyMint attestation extension of the leaf and the root
# certificate in base64) and deletes the key. A second key asks for the
# attestation of the device properties (brand, device, product, manufacturer,
# model) and only reports whether KeyMint accepted them.
#
# Both temporary keys are deleted whatever happens: every step is guarded, the
# cleanup runs before (leftovers of an interrupted run) and after the checks
# and reports whether each alias is gone; "app_process ... PeGmsAttest cleanup"
# runs the cleanup alone (pe_gms_diag.sh calls it again on exit).
#
# Assembled with google-smali: smali assemble --api 30 -o classes.dex PeGmsAttest.smali

.class public final LPeGmsAttest;
.super Ljava/lang/Object;
.source "PeGmsAttest.smali"


.method private static out(Ljava/lang/String;)V
    .registers 2
    sget-object v0, Ljava/lang/System;->out:Ljava/io/PrintStream;
    invoke-virtual {v0, p0}, Ljava/io/PrintStream;->println(Ljava/lang/String;)V
    return-void
.end method

.method private static cat(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;
    .registers 3
    new-instance v0, Ljava/lang/StringBuilder;
    invoke-direct {v0}, Ljava/lang/StringBuilder;-><init>()V
    invoke-virtual {v0, p0}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;
    invoke-virtual {v0, p1}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;
    invoke-virtual {v0}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;
    move-result-object v0
    return-object v0
.end method

.method private static hex([B)Ljava/lang/String;
    .registers 6
    if-nez p0, :notnull
    const-string v0, "none"
    return-object v0
    :notnull
    new-instance v0, Ljava/lang/StringBuilder;
    invoke-direct {v0}, Ljava/lang/StringBuilder;-><init>()V
    array-length v1, p0
    const/4 v2, 0x0
    :loop
    if-ge v2, v1, :done
    aget-byte v3, p0, v2
    and-int/lit16 v3, v3, 0xff
    or-int/lit16 v3, v3, 0x100
    invoke-static {v3}, Ljava/lang/Integer;->toHexString(I)Ljava/lang/String;
    move-result-object v3
    const/4 v4, 0x1
    invoke-virtual {v3, v4}, Ljava/lang/String;->substring(I)Ljava/lang/String;
    move-result-object v3
    invoke-virtual {v0, v3}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;
    add-int/lit8 v2, v2, 0x1
    goto :loop
    :done
    invoke-virtual {v0}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;
    move-result-object v0
    return-object v0
.end method

.method private static sha256([B)Ljava/lang/String;
    .registers 2
    const-string v0, "SHA-256"
    invoke-static {v0}, Ljava/security/MessageDigest;->getInstance(Ljava/lang/String;)Ljava/security/MessageDigest;
    move-result-object v0
    invoke-virtual {v0, p0}, Ljava/security/MessageDigest;->digest([B)[B
    move-result-object v0
    invoke-static {v0}, LPeGmsAttest;->hex([B)Ljava/lang/String;
    move-result-object v0
    return-object v0
.end method

.method private static report(Ljava/lang/String;Ljava/lang/Throwable;)V
    .registers 4
    invoke-virtual {p1}, Ljava/lang/Throwable;->toString()Ljava/lang/String;
    move-result-object v0
    invoke-static {p0, v0}, LPeGmsAttest;->cat(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;
    move-result-object v0
    invoke-static {v0}, LPeGmsAttest;->out(Ljava/lang/String;)V
    :cause
    invoke-virtual {p1}, Ljava/lang/Throwable;->getCause()Ljava/lang/Throwable;
    move-result-object p1
    if-eqz p1, :end
    invoke-virtual {p1}, Ljava/lang/Throwable;->toString()Ljava/lang/String;
    move-result-object v0
    const-string v1, "  cause: "
    invoke-static {v1, v0}, LPeGmsAttest;->cat(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;
    move-result-object v0
    invoke-static {v0}, LPeGmsAttest;->out(Ljava/lang/String;)V
    goto :cause
    :end
    return-void
.end method

# p0: key alias, p1: also attest the device properties (report only).
.method private static attest(Ljava/lang/String;Z)V
    .registers 14

    new-instance v0, Landroid/security/keystore/KeyGenParameterSpec$Builder;
    const/4 v1, 0x4
    invoke-direct {v0, p0, v1}, Landroid/security/keystore/KeyGenParameterSpec$Builder;-><init>(Ljava/lang/String;I)V
    const/4 v1, 0x1
    new-array v1, v1, [Ljava/lang/String;
    const/4 v2, 0x0
    const-string v3, "SHA-256"
    aput-object v3, v1, v2
    invoke-virtual {v0, v1}, Landroid/security/keystore/KeyGenParameterSpec$Builder;->setDigests([Ljava/lang/String;)Landroid/security/keystore/KeyGenParameterSpec$Builder;
    const-string v1, "pe-gms-diag"
    invoke-virtual {v1}, Ljava/lang/String;->getBytes()[B
    move-result-object v1
    invoke-virtual {v0, v1}, Landroid/security/keystore/KeyGenParameterSpec$Builder;->setAttestationChallenge([B)Landroid/security/keystore/KeyGenParameterSpec$Builder;
    if-eqz p1, :spec
    invoke-virtual {v0, p1}, Landroid/security/keystore/KeyGenParameterSpec$Builder;->setDevicePropertiesAttestationIncluded(Z)Landroid/security/keystore/KeyGenParameterSpec$Builder;
    :spec
    invoke-virtual {v0}, Landroid/security/keystore/KeyGenParameterSpec$Builder;->build()Landroid/security/keystore/KeyGenParameterSpec;
    move-result-object v0

    const-string v1, "EC"
    const-string v2, "AndroidKeyStore"
    invoke-static {v1, v2}, Ljava/security/KeyPairGenerator;->getInstance(Ljava/lang/String;Ljava/lang/String;)Ljava/security/KeyPairGenerator;
    move-result-object v1
    invoke-virtual {v1, v0}, Ljava/security/KeyPairGenerator;->initialize(Ljava/security/spec/AlgorithmParameterSpec;)V
    invoke-virtual {v1}, Ljava/security/KeyPairGenerator;->generateKeyPair()Ljava/security/KeyPair;

    invoke-static {v2}, Ljava/security/KeyStore;->getInstance(Ljava/lang/String;)Ljava/security/KeyStore;
    move-result-object v3
    const/4 v4, 0x0
    invoke-virtual {v3, v4}, Ljava/security/KeyStore;->load(Ljava/security/KeyStore$LoadStoreParameter;)V
    invoke-virtual {v3, p0}, Ljava/security/KeyStore;->getCertificateChain(Ljava/lang/String;)[Ljava/security/cert/Certificate;
    move-result-object v4

    if-nez v4, :chain
    const-string v5, "attest: no certificate chain"
    if-eqz p1, :nochain
    const-string v5, "attest_device_ids: no certificate chain"
    :nochain
    invoke-static {v5}, LPeGmsAttest;->out(Ljava/lang/String;)V
    return-void

    :chain
    array-length v5, v4
    invoke-static {v5}, Ljava/lang/String;->valueOf(I)Ljava/lang/String;
    move-result-object v6
    const-string v7, "attest: OK, chain_length="
    if-eqz p1, :label
    const-string v7, "attest_device_ids: OK, chain_length="
    :label
    invoke-static {v7, v6}, LPeGmsAttest;->cat(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;
    move-result-object v6
    invoke-static {v6}, LPeGmsAttest;->out(Ljava/lang/String;)V
    if-eqz p1, :certs
    return-void

    :certs
    const/4 v6, 0x0
    :loop
    if-ge v6, v5, :done
    aget-object v7, v4, v6
    check-cast v7, Ljava/security/cert/X509Certificate;

    # v11: 1 for the root (last) certificate; v8: the line prefix.
    const/4 v11, 0x0
    add-int/lit8 v8, v5, -0x1
    if-ne v6, v8, :notroot
    const/4 v11, 0x1
    const-string v8, "root"
    goto :prefix
    :notroot
    invoke-static {v6}, Ljava/lang/String;->valueOf(I)Ljava/lang/String;
    move-result-object v8
    const-string v9, "cert"
    invoke-static {v9, v8}, LPeGmsAttest;->cat(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;
    move-result-object v8
    :prefix

    invoke-virtual {v7}, Ljava/security/cert/X509Certificate;->getSubjectX500Principal()Ljavax/security/auth/x500/X500Principal;
    move-result-object v9
    invoke-virtual {v9}, Ljavax/security/auth/x500/X500Principal;->getName()Ljava/lang/String;
    move-result-object v9
    const-string v10, " subject="
    invoke-static {v8, v10}, LPeGmsAttest;->cat(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;
    move-result-object v10
    invoke-static {v10, v9}, LPeGmsAttest;->cat(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;
    move-result-object v10
    invoke-static {v10}, LPeGmsAttest;->out(Ljava/lang/String;)V

    invoke-virtual {v7}, Ljava/security/cert/X509Certificate;->getIssuerX500Principal()Ljavax/security/auth/x500/X500Principal;
    move-result-object v9
    invoke-virtual {v9}, Ljavax/security/auth/x500/X500Principal;->getName()Ljava/lang/String;
    move-result-object v9
    const-string v10, " issuer="
    invoke-static {v8, v10}, LPeGmsAttest;->cat(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;
    move-result-object v10
    invoke-static {v10, v9}, LPeGmsAttest;->cat(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;
    move-result-object v10
    invoke-static {v10}, LPeGmsAttest;->out(Ljava/lang/String;)V

    invoke-virtual {v7}, Ljava/security/cert/X509Certificate;->getPublicKey()Ljava/security/PublicKey;
    move-result-object v9
    invoke-interface {v9}, Ljava/security/Key;->getEncoded()[B
    move-result-object v9
    invoke-static {v9}, LPeGmsAttest;->sha256([B)Ljava/lang/String;
    move-result-object v9
    const-string v10, " pubkey_sha256="
    invoke-static {v8, v10}, LPeGmsAttest;->cat(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;
    move-result-object v10
    invoke-static {v10, v9}, LPeGmsAttest;->cat(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;
    move-result-object v10
    invoke-static {v10}, LPeGmsAttest;->out(Ljava/lang/String;)V

    if-nez v6, :noext
    const-string v9, "1.3.6.1.4.1.11129.2.1.17"
    invoke-virtual {v7, v9}, Ljava/security/cert/X509Certificate;->getExtensionValue(Ljava/lang/String;)[B
    move-result-object v9
    invoke-static {v9}, LPeGmsAttest;->hex([B)Ljava/lang/String;
    move-result-object v9
    const-string v10, "cert0 attestation_ext="
    invoke-static {v10, v9}, LPeGmsAttest;->cat(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;
    move-result-object v10
    invoke-static {v10}, LPeGmsAttest;->out(Ljava/lang/String;)V
    :noext

    if-eqz v11, :next
    invoke-virtual {v7}, Ljava/security/cert/X509Certificate;->getEncoded()[B
    move-result-object v9
    invoke-static {}, Ljava/util/Base64;->getEncoder()Ljava/util/Base64$Encoder;
    move-result-object v10
    invoke-virtual {v10, v9}, Ljava/util/Base64$Encoder;->encodeToString([B)Ljava/lang/String;
    move-result-object v9
    const-string v10, "root der_b64="
    invoke-static {v10, v9}, LPeGmsAttest;->cat(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;
    move-result-object v10
    invoke-static {v10}, LPeGmsAttest;->out(Ljava/lang/String;)V
    :next
    add-int/lit8 v6, v6, 0x1
    goto :loop

    :done
    return-void
.end method

# Deletes one temporary key and reports whether the alias is gone. Never throws.
.method private static cleanupOne(Ljava/security/KeyStore;Ljava/lang/String;Ljava/lang/String;)V
    .registers 6
    :try_start_c
    invoke-virtual {p0, p1}, Ljava/security/KeyStore;->containsAlias(Ljava/lang/String;)Z
    move-result v0
    if-eqz v0, :check
    invoke-virtual {p0, p1}, Ljava/security/KeyStore;->deleteEntry(Ljava/lang/String;)V
    :check
    invoke-virtual {p0, p1}, Ljava/security/KeyStore;->containsAlias(Ljava/lang/String;)Z
    move-result v0
    const-string v1, ": absent"
    if-eqz v0, :msg
    const-string v1, ": STILL PRESENT"
    :msg
    invoke-static {p2, p1}, LPeGmsAttest;->cat(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;
    move-result-object v2
    invoke-static {v2, v1}, LPeGmsAttest;->cat(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;
    move-result-object v2
    invoke-static {v2}, LPeGmsAttest;->out(Ljava/lang/String;)V
    :try_end_c
    .catch Ljava/lang/Throwable; {:try_start_c .. :try_end_c} :catch_c
    return-void
    :catch_c
    move-exception v0
    invoke-static {p2, p1}, LPeGmsAttest;->cat(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;
    move-result-object v1
    const-string v2, ": FAILED "
    invoke-static {v1, v2}, LPeGmsAttest;->cat(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;
    move-result-object v1
    invoke-static {v1, v0}, LPeGmsAttest;->report(Ljava/lang/String;Ljava/lang/Throwable;)V
    return-void
.end method

# Deletes both temporary keys (p0: the stage, for the report). Never throws.
.method private static cleanup(Ljava/lang/String;)V
    .registers 4
    const-string v0, "cleanup["
    invoke-static {v0, p0}, LPeGmsAttest;->cat(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;
    move-result-object v0
    const-string v1, "] "
    invoke-static {v0, v1}, LPeGmsAttest;->cat(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;
    move-result-object p0
    :try_start_k
    const-string v0, "AndroidKeyStore"
    invoke-static {v0}, Ljava/security/KeyStore;->getInstance(Ljava/lang/String;)Ljava/security/KeyStore;
    move-result-object v0
    const/4 v1, 0x0
    invoke-virtual {v0, v1}, Ljava/security/KeyStore;->load(Ljava/security/KeyStore$LoadStoreParameter;)V
    const-string v1, "pe_gms_diag_attest"
    invoke-static {v0, v1, p0}, LPeGmsAttest;->cleanupOne(Ljava/security/KeyStore;Ljava/lang/String;Ljava/lang/String;)V
    const-string v1, "pe_gms_diag_ids"
    invoke-static {v0, v1, p0}, LPeGmsAttest;->cleanupOne(Ljava/security/KeyStore;Ljava/lang/String;Ljava/lang/String;)V
    :try_end_k
    .catch Ljava/lang/Throwable; {:try_start_k .. :try_end_k} :catch_k
    return-void
    :catch_k
    move-exception v0
    const-string v1, "FAILED to open the keystore: "
    invoke-static {p0, v1}, LPeGmsAttest;->cat(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;
    move-result-object v1
    invoke-static {v1, v0}, LPeGmsAttest;->report(Ljava/lang/String;Ljava/lang/Throwable;)V
    return-void
.end method

.method public static main([Ljava/lang/String;)V
    .registers 6

    :try_start_0
    const-string v0, "android.security.keystore2.AndroidKeyStoreProvider"
    invoke-static {v0}, Ljava/lang/Class;->forName(Ljava/lang/String;)Ljava/lang/Class;
    move-result-object v0
    const-string v1, "install"
    const/4 v2, 0x0
    new-array v3, v2, [Ljava/lang/Class;
    invoke-virtual {v0, v1, v3}, Ljava/lang/Class;->getMethod(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;
    move-result-object v1
    const/4 v3, 0x0
    new-array v4, v2, [Ljava/lang/Object;
    invoke-virtual {v1, v3, v4}, Ljava/lang/reflect/Method;->invoke(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;
    :try_end_0
    .catch Ljava/lang/Throwable; {:try_start_0 .. :try_end_0} :catch_0
    goto :mode
    :catch_0
    move-exception v0
    const-string v1, "provider install: "
    invoke-static {v1, v0}, LPeGmsAttest;->report(Ljava/lang/String;Ljava/lang/Throwable;)V

    # "cleanup": only delete the temporary keys.
    :mode
    array-length v0, p0
    if-eqz v0, :run
    const/4 v1, 0x0
    aget-object v0, p0, v1
    const-string v1, "cleanup"
    invoke-virtual {v1, v0}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z
    move-result v1
    if-eqz v1, :run
    const-string v0, "separate"
    invoke-static {v0}, LPeGmsAttest;->cleanup(Ljava/lang/String;)V
    return-void

    :run
    const-string v0, "before"
    invoke-static {v0}, LPeGmsAttest;->cleanup(Ljava/lang/String;)V

    :try_start_1
    const-string v0, "pe_gms_diag_attest"
    const/4 v1, 0x0
    invoke-static {v0, v1}, LPeGmsAttest;->attest(Ljava/lang/String;Z)V
    :try_end_1
    .catch Ljava/lang/Throwable; {:try_start_1 .. :try_end_1} :catch_1
    goto :step2
    :catch_1
    move-exception v0
    const-string v1, "attest: FAILED "
    invoke-static {v1, v0}, LPeGmsAttest;->report(Ljava/lang/String;Ljava/lang/Throwable;)V

    :step2
    :try_start_2
    const-string v0, "pe_gms_diag_ids"
    const/4 v1, 0x1
    invoke-static {v0, v1}, LPeGmsAttest;->attest(Ljava/lang/String;Z)V
    :try_end_2
    .catch Ljava/lang/Throwable; {:try_start_2 .. :try_end_2} :catch_2
    goto :final
    :catch_2
    move-exception v0
    const-string v1, "attest_device_ids: FAILED "
    invoke-static {v1, v0}, LPeGmsAttest;->report(Ljava/lang/String;Ljava/lang/Throwable;)V

    # Reached whatever the checks did: both exceptions above are caught.
    :final
    const-string v0, "after"
    invoke-static {v0}, LPeGmsAttest;->cleanup(Ljava/lang/String;)V
    return-void
.end method
