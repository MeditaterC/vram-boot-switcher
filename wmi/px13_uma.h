/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef PX13_UMA_H
#define PX13_UMA_H

#ifdef __KERNEL__
#include <linux/errno.h>
#include <linux/types.h>
#else
#include <errno.h>
#include <stddef.h>
#include <stdint.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#endif

/* ASUS ATKD.WMNB DSTS. A six-byte header followed by 16-bit entries. */
#define PX13_MAX_BYTES   64U
#define PX13_MAX_ENTRIES ((PX13_MAX_BYTES - 6U) / 2U) /* includes Auto */
#define PX13_UNIT_MIB    512U
#define PX13_LIMIT_MIB   98304U

struct px13_uma {
	u32 current_mib; /* 0 indicates Auto, never a claim of 0 MiB VRAM */
	u32 available_mib[PX13_MAX_ENTRIES - 1];
	unsigned int count; /* explicit sizes only */
};

static inline u16 px13_word(const u8 *p)
{
	return (u16)(p[0] | (p[1] << 8));
}

/*
 * 6-byte header: total entry count, flags, active code. Codes begin with
 * Auto. Flags 0x3 mean that the device is present and units are 512 MiB.
 * Do not publish a partial result or invent the largest option.
 */
static inline int px13_decode(const u8 *p, size_t len, struct px13_uma *out)
{
	struct px13_uma parsed = { 0 };
	unsigned int n, i, active, prev = 0;
	int found;

	if (!out || !p || len < 6 || len > PX13_MAX_BYTES)
		return -EINVAL;

	n = px13_word(p);
	if (n < 2 || n > PX13_MAX_ENTRIES || px13_word(p + 2) != 3)
		return -EPROTO;
	if (len < 6U + 2U * n || px13_word(p + 6) != 0)
		return -EPROTO;
	/* Accept only the actual AML length or a zero-padded fixed buffer. */
	if (len != 6U + 2U * n && len != PX13_MAX_BYTES)
		return -EPROTO;
	for (i = 6U + 2U * n; i < len; i++)
		if (p[i])
			return -EPROTO;

	active = px13_word(p + 4);
	found = active == 0;
	for (i = 1; i < n; i++) {
		unsigned int code = px13_word(p + 6 + 2 * i);

		if (code <= prev || code > PX13_LIMIT_MIB / PX13_UNIT_MIB)
			return -EPROTO;
		parsed.available_mib[i - 1] = code * PX13_UNIT_MIB;
		if (code == active)
			found = 1;
		prev = code;
	}
	if (!found)
		return -EPROTO;

	parsed.count = n - 1;
	parsed.current_mib = active * PX13_UNIT_MIB;
	*out = parsed;
	return 0;
}
#endif
