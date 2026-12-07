# SPDX-License-Identifier: Apache-2.0
LOCAL_MODULE_CLASS := ETC
LOCAL_ODM_MODULE := true
LOCAL_MODULE_RELATIVE_PATH := $(patsubst %/,%,$(dir $(sheng_speaker_file)))
LOCAL_MODULE_STEM := $(notdir $(sheng_speaker_file))
LOCAL_PREBUILT_MODULE_FILE := $(call local-generated-sources-dir)/$(LOCAL_MODULE_STEM)

sheng_speaker_stock := vendor/xiaomi/sheng/proprietary/odm/etc/$(sheng_speaker_file)
sheng_speaker_delta := $(LOCAL_PATH)/$(LOCAL_MODULE_STEM).bsdiff
$(LOCAL_PREBUILT_MODULE_FILE): PRIVATE_DELTA := $(sheng_speaker_delta)
$(LOCAL_PREBUILT_MODULE_FILE): PRIVATE_PARENT := $(sheng_speaker_parent)
$(LOCAL_PREBUILT_MODULE_FILE): PRIVATE_CHILD := $(sheng_speaker_child)
$(LOCAL_PREBUILT_MODULE_FILE): $(sheng_speaker_stock) $(sheng_speaker_delta) $(HOST_OUT_EXECUTABLES)/bspatch
	@mkdir -p $(dir $@)
	$(hide) echo "$(PRIVATE_PARENT)  $<" | sha256sum -c -
	$(hide) $(HOST_OUT_EXECUTABLES)/bspatch $< $@.tmp $(PRIVATE_DELTA)
	$(hide) echo "$(PRIVATE_CHILD)  $@.tmp" | sha256sum -c -
	$(hide) mv -f $@.tmp $@

include $(BUILD_PREBUILT)
