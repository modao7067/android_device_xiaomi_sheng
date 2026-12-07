# SPDX-License-Identifier: Apache-2.0
LOCAL_PATH := $(call my-dir)

ifeq ($(TARGET_PRODUCT),custom_sheng)
# Deltas from the stock sheng ODM files to the readbacks in
# reports/sheng-harman-speaker-dual-bank-120501/odm-filesystem-verification.json.
include $(CLEAR_VARS)
LOCAL_MODULE := sheng_harman_speaker_forte
sheng_speaker_file := acdbdata/Forte/Forte_acdb_cal.acdb
sheng_speaker_parent := d9c2b9bf1281337bebfcaf498b2a9d12bd583f548a86bdf006cf5f8683bde6e4
sheng_speaker_child := c6387f49833bc40a432ede34e82a09d35d98667d9cd5ae9d51c0736cf60666ea
include $(LOCAL_PATH)/speaker-file.mk

include $(CLEAR_VARS)
LOCAL_MODULE := sheng_harman_speaker_bank
sheng_speaker_file := audio/misound_res_spk.bin
sheng_speaker_parent := 2e38e26259bd37c6f1cd0e2401bfddd5fc0cb3667ea914e3df65b39efcb3efba
sheng_speaker_child := 9fecd52389b78fb5db75fc522bc4ee11c28b9431a963629059410bb1bbcd588b
include $(LOCAL_PATH)/speaker-file.mk
endif
