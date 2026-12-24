// SPDX-License-Identifier: GPL-2.0-only
/*
 * ASUS ATK WMI. The only writable operation is a transition
 * to/from 96 GiB and, on failure, restoration of this transaction's old value.
 * No module parameters, raw WMI calls from userspace, or writes on load/exit.
 */
#define pr_fmt(fmt) KBUILD_MODNAME ": " fmt

#include <linux/capability.h>
#include <linux/mutex.h>
#include <linux/acpi.h>
#include <linux/init.h>
#include <linux/kobject.h>
#include <linux/module.h>
#include <linux/platform_data/x86/asus-wmi.h>
#include <linux/slab.h>
#include <linux/string.h>
#include <linux/sysfs.h>

#include "px13_uma.h"

#define PX13_VRAM_DEVICE 0x000600C4U

/* Pin the first live table for this load, independent of model or board. */
static struct px13_uma initial;
static struct kobject *uma_dir;
static DEFINE_MUTEX(uma_lock);
static u32 previous_mib, requested_mib;
static bool attempted, accepted;

static int __init check_interface(void)
{
	const char *uid;

	if (wmi_instance_count(ASUS_WMI_MGMT_GUID) != 1)
		return -ENODEV;

	uid = wmi_get_acpi_device_uid(ASUS_WMI_MGMT_GUID);
	return uid && !strcmp(uid, "ATK") ? 0 : -ENODEV;
}

static int read_status(struct px13_uma *out)
{
	/* WMNB creates five DWord fields in Arg2, including the unused ones. */
	__le32 args[5] = { cpu_to_le32(PX13_VRAM_DEVICE) };
	const struct acpi_buffer input = { sizeof(args), args };
	struct acpi_buffer output = { ACPI_ALLOCATE_BUFFER, NULL };
	const union acpi_object *obj;
	acpi_status status;
	int ret;

	/*
	 * Use the GUID helper exported on Ubuntu 7.0 so the shared ASUS
	 * management device is not rebound. The integer-only ASUS helper
	 * cannot return this variable-length status buffer.
	 */
	status = wmi_evaluate_method(ASUS_WMI_MGMT_GUID, 0,
				     ASUS_WMI_METHODID_DSTS, &input, &output);
	if (ACPI_FAILURE(status)) {
		pr_err("DSTS failed: ACPI status %#x\n", status);
		ret = -EIO;
		goto out;
	}
	obj = output.pointer;
	if (!obj || output.length < sizeof(*obj) ||
	    obj->type != ACPI_TYPE_BUFFER ||
	    obj->buffer.length > output.length - sizeof(*obj)) {
		pr_err("DSTS did not return a VRAM status buffer\n");
		ret = -EPROTO;
		goto out;
	}
	ret = px13_decode(obj->buffer.pointer, obj->buffer.length, out);
	/* The decoder verifies sorted, unique sizes in 512 MiB units. A
	 * transition needs an explicit current size, 96 GiB and a return size.
	 */
	if (!ret && (!out->current_mib || out->count < 2 ||
		     out->available_mib[out->count - 1] != PX13_LIMIT_MIB))
		ret = -EPROTO;
	if (!ret && initial.count &&
	    (initial.count != out->count ||
	     memcmp(initial.available_mib, out->available_mib,
		    initial.count * sizeof(u32))))
		ret = -EPROTO;
	if (ret)
		pr_err_ratelimited("invalid or unsupported UMA status\n");
out:
	kfree(output.pointer);
	return ret;
}

/* ASUS WMNB.DEVS copies IIA1 into SUBS and returns integer 1 on success.
 * IIA1 is measured in 512 MiB units. Never pass an amdgpu index here.
 */
static int set_capacity(u32 mib)
{
	__le32 args[5] = {
		cpu_to_le32(PX13_VRAM_DEVICE), cpu_to_le32(mib / PX13_UNIT_MIB)
	};
	const struct acpi_buffer input = { sizeof(args), args };
	struct acpi_buffer output = { ACPI_ALLOCATE_BUFFER, NULL };
	const union acpi_object *obj;
	acpi_status result;
	int ret = -EIO;

	result = wmi_evaluate_method(ASUS_WMI_MGMT_GUID, 0,
				     ASUS_WMI_METHODID_DEVS, &input, &output);
	obj = output.pointer;
	if (ACPI_SUCCESS(result) && obj && output.length >= sizeof(*obj) &&
	    obj->type == ACPI_TYPE_INTEGER && obj->integer.value == 1)
		ret = 0;
	kfree(output.pointer);
	return ret;
}

/* One coherent, fresh status per read. No separately cached capacity list. */
static ssize_t status_show(struct kobject *kobj, struct kobj_attribute *attr,
			   char *buf)
{
	struct px13_uma live;
	unsigned int i;
	int pos, ret;

	if (!capable(CAP_SYS_ADMIN))
		return -EPERM;
	mutex_lock(&uma_lock);
	ret = read_status(&live);
	mutex_unlock(&uma_lock);
	if (ret)
		return ret;
	pos = sysfs_emit(buf, "%u", live.current_mib);
	for (i = 0; i < live.count; i++)
		pos += sysfs_emit_at(buf, pos, " %u", live.available_mib[i]);
	return pos + sysfs_emit_at(buf, pos, "\n");
}

/* Match a complete decimal token against the exact validated firmware table. */
static u32 lookup(const char *data, size_t n)
{
	char text[12];
	unsigned int i;

	for (i = 0; i < initial.count; i++)
		if (scnprintf(text, sizeof(text), "%u", initial.available_mib[i]) == n &&
		    !memcmp(data, text, n))
			return initial.available_mib[i];
	return 0;
}

static int request_locked(const char *buf, size_t n)
{
	struct px13_uma live;
	const char *space;
	u32 before, target;
	int ret;

	if (n == 7 && !memcmp(buf, "restore", 7)) {
		/* DEVS may queue a next-boot change while DSTS still reports
		 * the previous value. Only undo our own acknowledged request.
		 */
		if (!accepted)
			return -ENOENT;
		ret = read_status(&live);
		if (ret)
			return ret;
		if (live.current_mib != previous_mib &&
		    live.current_mib != requested_mib)
			return -ESTALE;
		accepted = false;
		return set_capacity(previous_mib);
	}
	if (attempted)
		return -EALREADY;
	space = memchr(buf, ' ', n);
	if (!space)
		return -EINVAL;
	before = lookup(buf, space - buf);
	target = lookup(space + 1, n - (space - buf) - 1);
	if (!before || !target || before == target ||
	    (before != PX13_LIMIT_MIB && target != PX13_LIMIT_MIB))
		return -EINVAL;
	ret = read_status(&live);
	if (ret)
		return ret;
	if (live.current_mib != before)
		return -ESTALE;

	attempted = true;
	ret = set_capacity(target);
	if (!ret) {
		previous_mib = before;
		requested_mib = target;
		accepted = true;
	}
	return ret;
}

static ssize_t request_store(struct kobject *kobj, struct kobj_attribute *attr,
			     const char *buf, size_t count)
{
	int ret;

	if (!capable(CAP_SYS_ADMIN))
		return -EPERM;
	if (count < 2 || count > 12 || buf[count - 1] != '\n')
		return -EINVAL;
	mutex_lock(&uma_lock);
	ret = request_locked(buf, count - 1);
	mutex_unlock(&uma_lock);
	if (ret)
		return ret;
	return count;
}

static struct kobj_attribute status_attr = __ATTR(status, 0400, status_show, NULL);
static struct kobj_attribute request_attr = __ATTR_WO(request);

static struct attribute *uma_attrs[] = {
	&status_attr.attr, &request_attr.attr, NULL,
};
static const struct attribute_group uma_group = { .attrs = uma_attrs };

static int __init px13_uma_init(void)
{
	struct px13_uma live;
	int ret;

	ret = check_interface();
	if (ret) {
		pr_err("expected ASUS ATK WMI with one management instance\n");
		return ret;
	}
	ret = read_status(&live);
	if (ret)
		return ret;
	initial = live;
	uma_dir = kobject_create_and_add(KBUILD_MODNAME, kernel_kobj);
	if (!uma_dir)
		return -ENOMEM;
	ret = sysfs_create_group(uma_dir, &uma_group);
	if (ret)
		kobject_put(uma_dir);
	return ret;
}

static void __exit px13_uma_exit(void)
{
	sysfs_remove_group(uma_dir, &uma_group);
	kobject_put(uma_dir);
}

module_init(px13_uma_init);
module_exit(px13_uma_exit);

MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("ASUS ATK WMI 96 GiB UMA transition");
MODULE_VERSION("1.5.0");
