// SPDX-License-Identifier: GPL-2.0-only
/* The exact decoder included in the kernel module, without any ACPI calls. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "px13_uma.h"

struct sample {
	unsigned int count;
	u8 options[PX13_MAX_ENTRIES];
};

static const struct sample tables[] = {
	{ 6, {0, 1, 2, 4, 8, 16} },
	{ 8, {0, 1, 2, 4, 8, 16, 32, 48} },
	{ 9, {0, 1, 2, 4, 8, 16, 32, 64, 96} },
	{ 10, {0, 1, 2, 4, 8, 16, 32, 64, 128, 192} }
};

static unsigned int pass_count, reject_count;

static void reject(const u8 *bytes, size_t n)
{
	struct px13_uma result;
	u8 original[sizeof(result)];

	memset(&result, 0x5a, sizeof(result));
	memcpy(original, &result, sizeof(result));
	assert(px13_decode(bytes, n, &result) != 0);
	assert(!memcmp(original, &result, sizeof(result)));
	reject_count++;
}

static void accept(const struct sample *s, const u8 *bytes, size_t n,
		   unsigned int active)
{
	struct px13_uma result = {0};

	assert(px13_decode(bytes, n, &result) == 0);
	assert(result.current_mib == active * 512U);
	assert(result.count == s->count - 1);
	for (unsigned int i = 1; i < s->count; i++)
		assert(result.available_mib[i - 1] == s->options[i] * 512U);
	pass_count++;
}

static void test_table(const struct sample *s)
{
	u8 raw[PX13_MAX_BYTES + 2] = {0};
	u8 *p = raw + 1; /* deliberately unaligned */
	const size_t len = 6U + 2U * s->count;

	p[0] = (u8)s->count;
	p[2] = 3;
	for (unsigned int i = 0; i < s->count; i++)
		p[6 + 2 * i] = s->options[i];
	for (unsigned int i = 0; i < s->count; i++) {
		p[4] = s->options[i];
		accept(s, p, len, p[4]);
		accept(s, p, 64, p[4]);
	}
	for (size_t n = 0; n <= 65; n++)
		if (n != len && n != 64)
			reject(p, n);

	for (unsigned int i = 0; i < 256; i++) {
		p[4] = (u8)i;
		if (!memchr(s->options, (int)i, s->count))
			reject(p, len);
	}
	p[4] = 1;
	p[5] = 1;
	reject(p, len);
	p[5] = 0;
	p[63] = 1;
	reject(p, 64);
	p[63] = 0;
	for (unsigned int i = 0; i < 4; i++) {
		u8 original = p[i];

		for (unsigned int v = 0; v < 256; v++) {
			if (v == original)
				continue;
			p[i] = (u8)v;
			reject(p, len);
		}
		p[i] = original;
	}
	p[6] = 1;
	reject(p, len);
	p[6] = 0;
	p[10] = 1;
	reject(p, len);
	p[10] = 6;
	reject(p, len);
	p[10] = 2;
	p[len - 2] = 193;
	reject(p, len);
	p[len - 1] = 1;
	reject(p, len);
}

/* Tests can feed a single binary fixture to the exact production decoder. */
static int decode_fixture(void)
{
	u8 bytes[PX13_MAX_BYTES + 1];
	struct px13_uma result;
	size_t n = fread(bytes, 1, sizeof(bytes), stdin);

	if (ferror(stdin) || px13_decode(bytes, n, &result))
		return 1;
	printf("%u", result.current_mib);
	for (unsigned int i = 0; i < result.count; i++)
		printf(" %u", result.available_mib[i]);
	putchar('\n');
	return 0;
}

int main(int argc, char **argv)
{
	u8 sample[26] = { 10,0,3,0,1,0,0,0,1,0,2,0,4,0,8,0,16,0,
			  32,0,64,0,128,0,192,0 };

	if (argc == 2 && !strcmp(argv[1], "--decode"))
		return decode_fixture();
	if (argc != 1)
		return 2;
	reject(NULL, 0);
	assert(px13_decode(sample, sizeof(sample), NULL) == -EINVAL);
	for (size_t i = 0; i < sizeof(tables) / sizeof(tables[0]); i++)
		test_table(&tables[i]);
	accept(&tables[3], sample, sizeof(sample), 1);
	printf("Decoder OK: %u valid, %u invalid cases, four BIOS profiles\n",
	       pass_count, reject_count);
	return 0;
}
