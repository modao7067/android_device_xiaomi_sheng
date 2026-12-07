# SPDX-License-Identifier: Apache-2.0
LOCAL_PATH := $(call my-dir)

ifeq ($(TARGET_PRODUCT),custom_sheng)
# Reconstruct the calibrated files from the extracted stock sheng ODM inputs.
include $(CLEAR_VARS)
LOCAL_MODULE := sheng_harman_speaker_forte
sheng_speaker_file := acdbdata/Forte/Forte_acdb_cal.acdb
sheng_speaker_parent := d9c2b9bf1281337bebfcaf498b2a9d12bd583f548a86bdf006cf5f8683bde6e4
sheng_speaker_child := 17519fd49d919628db54f39499563df0e4eb3763870b3b92fc27992023c0a2be
include $(LOCAL_PATH)/speaker-file.mk

include $(CLEAR_VARS)
LOCAL_MODULE := sheng_harman_speaker_bank
sheng_speaker_file := audio/misound_res_spk.bin
sheng_speaker_parent := 2e38e26259bd37c6f1cd0e2401bfddd5fc0cb3667ea914e3df65b39efcb3efba
sheng_speaker_child := 9fecd52389b78fb5db75fc522bc4ee11c28b9431a963629059410bb1bbcd588b
include $(LOCAL_PATH)/speaker-file.mk

include $(CLEAR_VARS)
LOCAL_MODULE := sheng_harman_headphone_bank
sheng_speaker_file := audio/misound_res_headphone.bin
sheng_speaker_parent := 5790b53a623e9bbca874795d5a62e2feada3a25cd22ecdcf4235f7eb64b426aa
sheng_speaker_child := e64f1d27734461c6448043dc8cf5e17ac05f0d8cbd7f1b1d503218b3e703381b
include $(LOCAL_PATH)/speaker-file.mk
endif
