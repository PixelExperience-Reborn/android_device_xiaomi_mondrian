# SPDX-FileCopyrightText: PixelExperience-Reborn
# SPDX-License-Identifier: Apache-2.0
#
# The members of miui.os.Build that the HyperOS face engine (com.miui.face)
# reads, for an Android 17 build without the HyperOS framework: the device
# name of android.os.Build, a phone, and the global edition, so that the
# engine takes the region list of the global firmware (FeatureParser.smali).
# tools/pack_miuiface.py assembles this directory into classes2.dex.

.class public final Lmiui/os/Build;
.super Ljava/lang/Object;
.source "Build.smali"


.field public static final DEVICE:Ljava/lang/String;

.field public static final IS_INTERNATIONAL_BUILD:Z = true

.field public static final IS_TABLET:Z = false


.method static constructor <clinit>()V
    .registers 1

    sget-object v0, Landroid/os/Build;->DEVICE:Ljava/lang/String;

    sput-object v0, Lmiui/os/Build;->DEVICE:Ljava/lang/String;

    return-void
.end method

.method private constructor <init>()V
    .registers 1

    invoke-direct {p0}, Ljava/lang/Object;-><init>()V

    return-void
.end method

# The region of the global edition: the engine looks it up in the region list
# of the global firmware, which holds "ALL".
.method public static getRegion()Ljava/lang/String;
    .registers 1

    const-string v0, "GLOBAL"

    return-object v0
.end method
