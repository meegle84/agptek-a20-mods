/*
 * Runs pieces of the player's own MIPS16e code (BREC and the vendor NAND driver) in qemu-user.
 * The page read/write, erase, log and power-off functions are replaced by the hooks below, which
 * work on `space`: the two LFI copies as the driver's own sector addressing shows them.
 * The boot records live in `nand`, the first blocks of the memory, which the page hooks program and erase.
 * The FTL and the NAND commands are NOT emulated; what the boot ROM does is rewritten here from its disassembly.
 * argv is a list of steps on the two copies, in order:
 *   load SECTOR FILE    put a file there directly          flip OFFSET         damage one byte
 *   boot                run the BREC's "check lfi"         write SECTOR FILE   write through the driver
 *   end                 the vendor's final step 0xff000000 same SECTOR FILE    say if the contents match
 * and on the boot records:
 *   brec SECTOR FILE    write through the driver (0x46)    mbrec 0 FILE        write through the driver (0x40)
 *   spoil BLOCK         damage one byte of every page      bad BLOCK           mark it as a factory bad block
 *   holds BLOCK FILE    say if the contents match          rom                 start the chip: ROM, then the real MBREC
 */
#include <setjmp.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <ucontext.h>

#define RAM 0x1fc00000u
#define RAM_SIZE 0x50000u
#define COPY_SECTORS 0xe000u
#define SPACE_SECTORS (2 * COPY_SECTORS)

#define NAND_REGS 0x70000u      /* run.py moves the controller's 0xc0070000 here */
#define BLOCKS 8
#define PAGES 256
#define PAGE 0x2000u

static uint8_t *space;
static jmp_buf power_off;
static uint8_t nand[BLOCKS][PAGES][PAGE], programmed[BLOCKS][PAGES], bad[BLOCKS];

static void die(const char *why) { printf("harness: %s\n", why); fflush(stdout); exit(1); }

static uint32_t h_read(uint32_t sector, uint8_t *buf, uint32_t n)
{
    if (sector + n > SPACE_SECTORS) die("read outside the LFI");
    memcpy(buf, space + sector * 512, n * 512);
    return 0;
}

static uint32_t h_write(uint32_t sector, const uint8_t *buf, uint32_t n)
{
    static uint32_t next = ~0u;

    if (sector + n > SPACE_SECTORS) die("write outside the LFI");
    memcpy(space + sector * 512, buf, n * 512);
    if (sector != next) printf("write from sector 0x%x\n", sector);
    next = sector + n;
    return 0;
}

static uint32_t h_print(const char *text) { printf("log: %s\n", text); return 0; }
static uint32_t h_erase(uint32_t zone, uint32_t block) { printf("ERASE block %u\n", block); return 0; }
static uint32_t h_logical(uint32_t sector, void *buf, uint32_t n) { static int once; if (!once++) printf("logical write from 0x%x\n", sector); return 0; }
static uint32_t h_zero(void) { return 0; }
static uint32_t h_ceil(uint32_t a, uint32_t b) { return (a + b - 1) / b; }
static uint32_t h_off(void) { longjmp(power_off, 1); }

static uint32_t h_copy(const void *from, void *to, uint32_t words) { memcpy(to, from, words * 4); return 0; }

static uint32_t h_sum(const uint16_t *p, uint32_t size)
{
    uint16_t sum = 0;

    for (; size; size -= 2) sum += *p++;
    return sum;
}

/* R:0x458. The ROM and the MBREC use it on both records; 0 means good. */
static uint32_t h_check(const uint16_t *p, uint32_t size) { return p[0] != (uint16_t)(h_sum(p + 1, size - 2) + 0x1234); }

struct page { const uint8_t *data; void *tag; uint16_t block, page; uint8_t zone, sector, sectors; };

static uint32_t h_program(const struct page *p)
{
    if (p->block >= BLOCKS || p->page >= PAGES || (p->sector + p->sectors) * 512u > PAGE) die("program outside the boot blocks");
    if (programmed[p->block][p->page]++) die("page programmed twice");
    memcpy(nand[p->block][p->page] + p->sector * 512, p->data, p->sectors * 512);
    return 0;
}

static uint32_t h_erase_boot(uint32_t zone, uint32_t block)
{
    if (block >= BLOCKS) die("erase outside the boot blocks");
    printf("erase block %u\n", block);
    memset(nand[block], 0xff, sizeof(nand[block]));
    memset(programmed[block], 0, sizeof(programmed[block]));
    return 0;
}

static uint32_t h_good_block(uint32_t zone, uint32_t block) { return block < BLOCKS && !bad[block]; }

/* The ROM services that the MBREC calls through its table at 0xbfc34000. */
static uint32_t h_read_page(const uint32_t *row_and_buffer, const uint8_t *conf)
{
    uint32_t row = row_and_buffer[0];

    if (row / PAGES >= BLOCKS) die("read outside the boot blocks");
    memcpy((void *)row_and_buffer[1], nand[row / PAGES][row % PAGES], *(const uint16_t *)(conf + 10));
    return 0;
}

static uint32_t h_start_brec(uint32_t entry, uint32_t adfu, uint32_t block)
{
    printf("RESULT the MBREC starts the BREC of block %u\n", block);
    longjmp(power_off, 1);
}

static uint32_t h_adfu(void) { printf("RESULT recovery mode, called by the MBREC\n"); longjmp(power_off, 1); }

/* MIPS16: lw $v0, 8(pc) ; move $t9, $v0 ; jr $v0 ; nop ; .word target. All hooks are called with jal from MIPS16. */
static void hook(uint32_t at, void *target)
{
    uint16_t *p = (uint16_t *)(at & ~1u);
    uint32_t lit = ((uint32_t)p & ~3u) + 8;

    p[0] = 0xb200 | (lit - ((uint32_t)p & ~3u)) >> 2;
    p[1] = 0x653a;
    p[2] = 0xea00;
    p[3] = 0x6500;
    *(uint32_t *)lit = (uint32_t)target;
}

/* MIPS32 "return 0", for the ROM's interrupt lock and unlock, called with jalx or jalr. */
static void rom_nop(uint32_t at) { uint32_t *p = (uint32_t *)at; p[0] = 0x03e00008; p[1] = 0x00001021; }

static void geometry(uint32_t g)
{
    *(uint8_t *)(g + 8) = 1;
    *(uint8_t *)(g + 11) = *(uint8_t *)(g + 12) = 16;       /* sectors per page */
    *(uint16_t *)(g + 14) = 28;                             /* LFI blocks, both copies */
    *(uint32_t *)(g + 16) = SPACE_SECTORS;
    *(uint16_t *)(g + 20) = *(uint16_t *)(g + 22) = *(uint16_t *)(g + 24) = 256;    /* pages per block */
}

typedef uint32_t (*fn4)(uint32_t, uint32_t, uint32_t, void *);

static uint8_t data[SPACE_SECTORS * 512];

static uint32_t load(const char *fn, uint8_t *to, size_t max)
{
    FILE *f = fopen(fn, "rb");
    size_t n = f ? fread(to, 1, max, f) : 0;

    if (!n) die(fn);
    fclose(f);
    return n;
}

static void prepare(const char *code, uint32_t base)
{
    memset((void *)RAM, 0, RAM_SIZE);
    load(code, (void *)base, 0x10000);
    hook(0x1fc08ea0, h_ceil);
    rom_nop(0x1fc08eb0);
    rom_nop(0x1fc08ebc);
}

static void boot(void)
{
    prepare("brec.img", 0x1fc1d000);
    geometry(0x1fc1bcd0);
    *(uint32_t *)(0x1fc1bc3c + 4) = 0x1fc1d000;     /* the BREC header, with the firmware size */
    *(uint32_t *)0x1fc1bc2c = 0x1fc1d080;
    hook(0x1fc2315c, h_read);
    hook(0x1fc2455c, h_write);
    hook(0x1fc246e4, h_zero);
    hook(0x1fc25d10, h_print);
    hook(0x1fc26ae8, h_off);
    hook(0x1fc273ec, h_zero);
    /* Run only "check lfi": from the entry's `save` jump to 0x1d302, and return at 0x1d374. */
    *(uint16_t *)0x1fc1d230 = 0x1068;
    memmove((void *)0x1fc1d374, (void *)0x1fc1d472, 4);
    __builtin___clear_cache((void *)RAM, (void *)(RAM + RAM_SIZE));
    if (setjmp(power_off)) {
        printf("RESULT power off\n");
        return;
    }
    ((fn4)0x1fc1d22d)(0, 0, 0, 0);
    printf("RESULT boots from copy 1\n");
}

/* n = 0: the final step. Otherwise n sectors, in 32-sector pieces as adfus sends them. */
static void driver(uint32_t sector, uint32_t n)
{
    fn4 flash = (fn4)0x1fc21d45;
    uint32_t s;

    prepare("fwsc.img", 0x1fc1e000);
    geometry(0x1fc24cd4);
    hook(0x1fc202cc, h_read);
    hook(0x1fc203c0, h_write);
    hook(0x1fc20548, h_zero);
    hook(0x1fc20068, h_print);
    hook(0x1fc22280, h_erase);
    hook(0x1fc21284, h_logical);
    hook(0x1fc2111c, h_zero);
    hook(0x1fc2262c, h_zero);
    __builtin___clear_cache((void *)RAM, (void *)(RAM + RAM_SIZE));
    if (!n)
        flash(0xff, 0, 0, 0);
    for (s = 0; s < n; s += 32)
        flash(0xc0, sector + s, n - s < 32 ? n - s : 32, data + s * 512);
}

/* Boot records: type 0x40 (MBREC) or 0x46 (BREC), n sectors in 32-sector pieces. */
static void driver_boot(uint32_t type, uint32_t sector, uint32_t n)
{
    uint32_t s;

    prepare("fwsc.img", 0x1fc1e000);
    load("info", (void *)0x1fc24c00, 64);
    geometry(0x1fc24cd4);
    *(uint8_t *)(0x1fc24cd4 + 10) = 40;             /* ECC bits, byte 18 of the NAND record */
    *(uint8_t *)0x1fc24d83 = 5;                     /* table of fast pages */
    *(uint32_t *)0x1fc24dc4 = 0x1fc1e000;           /* the driver's header; the table is at +0x100 */
    *(uint32_t *)0x1fc24e64 = 0x1fc24c00;
    *(uint8_t *)0x1fc24e28 = 1;                     /* blocks per BREC, and blocks before the firmware (D:0x1e366) */
    *(uint8_t *)0x1fc24e70 = 5;
    hook(0x1fc20068, h_print);
    hook(0x1fc2262c, h_copy);
    hook(0x1fc22280, h_erase_boot);
    hook(0x1fc22988, h_program);
    hook(0x1fc23780, h_good_block);
    hook(0x1fc08c88, h_sum);
    __builtin___clear_cache((void *)RAM, (void *)(RAM + RAM_SIZE));
    ((fn4)0x1fc21681)(0, 0, 0, 0);                  /* choose the blocks, as the driver does when it starts */
    printf("BREC blocks %u %u\n", *(uint16_t *)0x1fc24e34, *(uint16_t *)0x1fc24e36);
    for (s = 0; s < n; s += 32)
        ((fn4)0x1fc21d45)(type, sector + s, n - s < 32 ? n - s : 32, data + s * 512);
}

/* R:0xcb0 and R:0x530: look for a good MBREC in six pages and run it, or else enter recovery mode. */
static void rom(void)
{
    static void *const services[] = {h_check, h_read_page, h_adfu, h_start_brec};
    static const uint32_t slots[] = {0x04, 0x10, 0x14, 0x18};
    uint32_t i, o, row;

    for (i = 0; i < 6; i++) {
        row = (0x20 << i) & ~0x20;
        const uint8_t *p = nand[row / PAGES][row % PAGES];
        if ((p[2] == 0xa5 || p[2] == 0x5a) && !h_check((const uint16_t *)p, p[2] == 0xa5 ? 0x200 : 0x400)) break;
    }
    if (i == 6) {
        printf("RESULT recovery mode, called by the ROM\n");
        return;
    }
    memset((void *)RAM, 0, RAM_SIZE);
    memcpy((void *)0x1fc1c000, nand[row / PAGES][row % PAGES], 0x400);
    for (o = 0x38; o < 0x288; o += 4) {             /* its literals, moved to user memory */
        uint32_t *word = (uint32_t *)(0x1fc1c000 + o);
        if (*word >> 20 == 0xbfc) *word &= 0x1fffffff;
        else if (*word >> 8 == 0xc00700) *word = NAND_REGS + (*word & 0xff);
    }
    for (i = 0; i < 4; i++) {
        hook(0x1fc48000 + i * 16, services[i]);
        *(uint32_t *)(0x1fc34000 + slots[i]) = 0x1fc48001 + i * 16;
    }
    __builtin___clear_cache((void *)RAM, (void *)(RAM + RAM_SIZE));
    if (!setjmp(power_off))
        ((fn4)0x1fc1c08d)(0, 0, 0, 0);
}

/* The BREC only uses the fast pages, in the order of the driver's table. Page 0 is the same for both records. */
static int holds(uint32_t block, uint32_t n)
{
    static uint8_t code[0x10000];
    uint32_t i;

    load("fwsc.img", code, sizeof(code));
    for (i = 0; i * PAGE < n; i++)
        if (memcmp(nand[block][code[0x100 + i]], data + i * PAGE, n - i * PAGE < PAGE ? n - i * PAGE : PAGE)) return 0;
    return 1;
}

static void crash(int sig, siginfo_t *info, void *context)
{
    ucontext_t *u = context;

    printf("CRASH signal %d at 0x%x, pc 0x%x, ra 0x%x\n", sig, (uint32_t)info->si_addr,
           (uint32_t)u->uc_mcontext.pc, (uint32_t)u->uc_mcontext.gregs[31]);
    exit(1);
}

int main(int argc, char **argv)
{
    struct sigaction action = {.sa_sigaction = crash, .sa_flags = SA_SIGINFO};
    uint32_t at, n;

    sigaction(SIGBUS, &action, NULL);
    sigaction(SIGSEGV, &action, NULL);
    sigaction(SIGILL, &action, NULL);

    setvbuf(stdout, NULL, _IOLBF, 0);
    space = malloc(SPACE_SECTORS * 512);
    if (!space) die("no memory");
    memset(space, 0xff, SPACE_SECTORS * 512);
    if (mmap((void *)RAM, RAM_SIZE, 7, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED, -1, 0) != (void *)RAM) die("mmap");
    if (mmap((void *)NAND_REGS, 0x1000, 3, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED, -1, 0) != (void *)NAND_REGS) die("mmap");
    memset(nand, 0xff, sizeof(nand));
    while (*++argv) {
        if (!strcmp(*argv, "boot")) {
            boot();
        } else if (!strcmp(*argv, "end")) {
            driver(0, 0);
        } else if (!strcmp(*argv, "flip")) {
            space[strtoul(*++argv, 0, 0)] ^= 1;
        } else if (!strcmp(*argv, "rom")) {
            rom();
        } else if (!strcmp(*argv, "bad")) {
            bad[strtoul(*++argv, 0, 0) % BLOCKS] = 1;
        } else if (!strcmp(*argv, "spoil")) {
            at = strtoul(*++argv, 0, 0) % BLOCKS;
            for (n = 0; n < PAGES; n++) nand[at][n][0x300] ^= 1;
        } else {
            const char *what = *argv;
            at = strtoul(*++argv, 0, 0);
            n = load(*++argv, data, sizeof(data));
            if (!strcmp(what, "load"))
                memcpy(space + at * 512, data, n);
            else if (!strcmp(what, "write"))
                driver(at, n / 512);
            else if (!strcmp(what, "brec") || !strcmp(what, "mbrec"))
                driver_boot(*what == 'b' ? 0x46 : 0x40, at, n / 512);
            else if (!strcmp(what, "holds"))
                printf("block %u %s %s\n", at, *argv, at < BLOCKS && holds(at, n) ? "same" : "DIFFERS");
            else
                printf("%s %s\n", *argv, memcmp(space + at * 512, data, n) ? "DIFFERS" : "same");
        }
    }
    return 0;
}
