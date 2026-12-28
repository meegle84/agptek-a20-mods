/* A simulated screen, clock, keys and settings area, for the harness of each game (after its source). */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static u32 now, color, rng, waits, limit, quit_with, key_queue[8], keys, app_queue, redraws, drawn, fills, pauses, paused, quiet,
    fills_after_message;
static u16 screen[160][128];
static u8 saved[6][512];                    /* the sectors from 0x3c00 on */

#define CHECK_THAT(c) do { if (!(c)) { printf("line %d: %s\n", __LINE__, #c); exit(1); } } while (0)

u32 test_random(void) { rng = rng * 1103515245 + 12345; return rng >> 8; }
u32 test_clock(void) { return now; }
void test_color(u32 c) { CHECK_THAT(c < 0x10000); color = c; }

void test_fill(struct region *r)
{
    CHECK_THAT(r->width && r->height && r->x + r->width <= 128 && r->y + r->height <= 160);
    for (int y = r->y; y < r->y + r->height; y++)
        for (int x = r->x; x < r->x + r->width; x++)
            screen[y][x] = color;
    drawn = drawn * 31 + (r->x | r->y << 8 | r->width << 16 | (u32)r->height << 24);
    drawn = drawn * 31 + color;
    fills++;
}

static u8 *sector(u32 address)
{
    CHECK_THAT(address % 512 == 0 && address >= SAVE_BLOCKS && address <= SAVE_RECORDS);
    return saved[(address - SAVE_BLOCKS) / 512];
}

void test_vm_read(void *p, u32 address, u32 size) { CHECK_THAT(size <= 512); memcpy(p, sector(address), size); }

void test_vm_write(void *p, u32 address)
{
    /* The player writes a sector, whatever follows the game; the sum only covers the game. */
    memcpy(sector(address), p, address == SAVE_RECORDS ? sizeof(struct records) : sizeof(struct game));
}

void test_wait(void) { now += 10; waits++; }

u32 test_key(struct key_msg *m)
{
    static const u8 codes[] = {KEY_PREV, KEY_NEXT, KEY_UP, KEY_DOWN, KEY_ENTER};
    u32 r = test_random();

    memset(m, 0, sizeof(*m));
    if (keys) {
        u32 k = key_queue[--keys];
        m->key = k & 0xff;
        m->action = k & 0xff00;
        return 1;
    }
    if (waits >= limit) {
        m->key = KEY_RETURN;
        m->action = RELEASED;
        return 1;
    }
    if (r % 8 || quiet)
        return 0;
    if (pauses && !paused && r / 8 % 100 == 7) {     /* a second one would leave the game */
        paused = 1;
        m->key = KEY_RETURN;
        m->action = RELEASED;
        return 1;
    }
    m->key = codes[r / 8 % 40 ? r / 320 % 4 : 4];
    m->action = r / 1280 % 3 ? PRESSED : HELD;
    if (m->action == PRESSED)
        paused = 0;
    return 1;
}

u32 test_app_msg(struct app_msg *m)
{
    m->words[0] = app_queue;
    app_queue = 0;
    if (m->words[0])
        fills_after_message = fills + 1;            /* one to clear the screen */
    return m->words[0] != 0;
}

u32 test_key_event(u32 *e) { *e = 0xabcd0077; return 1; }
u32 test_box(u32 e) { CHECK_THAT(e == 0x77); redraws++; memset(screen, 0x55, sizeof(screen)); return quit_with; }

static void picture(const char *name)
{
    FILE *f = fopen(name, "wb");

    fprintf(f, "P6 128 160 255\n");
    for (int i = 0; i < 128 * 160; i++) {
        u16 c = screen[i / 128][i % 128];
        u8 rgb[3] = {(c >> 11) * 255 / 31, (c >> 5 & 63) * 255 / 63, (c & 31) * 255 / 31};
        fwrite(rgb, 1, 3, f);
    }
    fclose(f);
}

/* What is on the screen must be what drawing everything again would give. */
static void check_screen(struct game *g)
{
    static u16 before[160][128];

    memcpy(before, screen, sizeof(screen));
    draw_all(g);
    CHECK_THAT(!memcmp(before, screen, sizeof(screen)));
}
