# SPDX-FileCopyrightText: PixelExperience-Reborn
# SPDX-License-Identifier: Apache-2.0
#
# The device feature lookup of miui.util.FeatureParser that the HyperOS face
# engine (com.miui.face) uses when it starts: the regions in which face
# unlock is offered. HyperOS reads them from the device features file; this
# build offers it everywhere ("ALL"), as the global firmware does. Every other
# feature is unknown (null), which the engine treats as unsupported.

.class public final Lmiui/util/FeatureParser;
.super Ljava/lang/Object;
.source "FeatureParser.smali"


.method private constructor <init>()V
    .registers 1

    invoke-direct {p0}, Ljava/lang/Object;-><init>()V

    return-void
.end method

.method public static getStringArray(Ljava/lang/String;)[Ljava/lang/String;
    .registers 3

    const-string v0, "support_face_unlock_region_global"

    invoke-virtual {v0, p0}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result v0

    if-eqz v0, :unknown

    const/4 v0, 0x1

    new-array v0, v0, [Ljava/lang/String;

    const/4 v1, 0x0

    const-string p0, "ALL"

    aput-object p0, v0, v1

    return-object v0

    :unknown
    const/4 v0, 0x0

    return-object v0
.end method
