/*
 * Runs the compiled banks of the patched tools.ap under qemu-mipsel, at their real addresses. The system
 * functions it calls are MIPS16 stubs at their real addresses. As in chip_firmware.h, the test clears
 * the top 3 bits of the ROM addresses in the banks, because qemu's user mode has no memory above 2 GB.
 */
#include <signal.h>
#include <sys/mman.h>
#include <ucontext.h>
#include <unistd.h>

#define GARBAGE 0xabcdef00u             /* callers may only trust the low byte of a bool */

static u32 chip_kernel(u32 a, u32 b, u32 c, u32 f)
{
    if (f == 0x12 || f == 0x13) {
        CHECK_THAT(f == 0x12 || !c);
        return f == 0x12 ? test_vm_read((void *)a, b, c) : test_vm_write((void *)a, b), 0;
    }
    CHECK_THAT(!b && !c && a == (f == 0x31));
    if (f == 0x31)
        return test_wait(), 0;
    CHECK_THAT(f == 0x1c || f == 0x35);
    return f == 0x1c ? test_clock() : test_random();
}

static u32 chip_ui(u32 a, u32 b, u32 c, u32 f)
{
    CHECK_THAT(!b && !c && (f == 18 || f == 20));
    if (f == 20)
        test_color(a);
    else
        test_fill((struct region *)a);
    return GARBAGE;
}

static u32 chip_key(struct key_msg *m) { return GARBAGE | test_key(m); }
static u32 chip_app_msg(struct app_msg *m) { return GARBAGE | test_app_msg(m); }
static u32 chip_dispatch(struct app_msg *m) { return DISPATCH(m); }
static u32 chip_key_event(struct key_msg *m, u32 *e, u32 z) { CHECK_THAT(!z); return GARBAGE | test_key_event(e); }

static void map(u32 address)
{
    u32 page = address & ~0xfffu;

    CHECK_THAT(mmap((void *)page, 0x2000, PROT_READ | PROT_WRITE | PROT_EXEC,
                    MAP_FIXED | MAP_PRIVATE | MAP_ANONYMOUS, -1, 0) == (void *)page);
}

static u32 banks[8], bank_count, loaded = ~0u, swaps;

static u32 bank_of(u32 address)
{
    u32 i = 0;

    while (i < bank_count && address - banks[i] >= 0x800)
        i++;
    return i;
}

/* Only one bank is in memory, as in the player. Running code of another one loads it, but code that
 * reads data of another one would lose itself, load itself again and never get further. */
static void swap_bank(int signal, siginfo_t *info, void *context)
{
    u32 pc = ((ucontext_t *)context)->uc_mcontext.pc, bank = bank_of((u32)info->si_addr);

    (void)signal;
    if (bank == bank_count || bank == loaded || bank_of(pc) != bank) {
        printf("bad access to %08x from %08x\n", (u32)info->si_addr, pc);
        fflush(stdout);
        _exit(1);
    }
    if (loaded != ~0u)
        mprotect((void *)(banks[loaded] & ~0xfffu), 0x2000, PROT_NONE);
    mprotect((void *)(banks[bank] & ~0xfffu), 0x2000, PROT_READ | PROT_WRITE | PROT_EXEC);
    loaded = bank;
    swaps++;
}

/* b body; body: lw $2, target; jr $2; move $25, $2 (the harness is PIC). */
static void stub(u32 address, u32 body, void *target)
{
    *(u16 *)address = 0x1000 | (((body - address - 2) / 2) & 0x7ff);
    ((u16 *)body)[0] = 0xb202;
    ((u16 *)body)[1] = 0xea00;
    ((u16 *)body)[2] = 0x653a;
    ((void **)body)[2] = target;
}

static u32 chip_games(void)
{
    FILE *f = fopen("/tmp/bank.bin", "rb");
    u32 result, target, bank;                   /* of the patched call; address of each bank */

    CHECK_THAT(f && fread(&target, sizeof target, 1, f) == 1);
    while (fread(&bank, sizeof bank, 1, f) == 1) {
        map(bank);
        CHECK_THAT(fread((void *)bank, 1, 0x800, f) == 0x800);
        __builtin___clear_cache((char *)bank, (char *)bank + 0x800);
        mprotect((void *)(bank & ~0xfffu), 0x2000, PROT_NONE);
        CHECK_THAT(bank_count < 8);
        banks[bank_count++] = bank;
    }
    fclose(f);
    map(0x1fc1e000);
    map(0x4855fa64);
    map(0x48c1f800);
    stub(0x1fc1ef1c, 0x1fc1ef30, chip_key);
    stub(0x1fc1efc0, 0x1fc1efd0, chip_app_msg);
    stub(0x1fc1f0e4, 0x1fc1f0f0, chip_dispatch);
    stub(0x1fc1f1a8, 0x1fc1f1c0, chip_kernel);
    stub(0x1fc1f1ac, 0x1fc1f1d0, chip_ui);
    stub(0x4855fa64, 0x4855fa70, chip_key_event);
    stub(0x48c1f800, 0x48c1f810, test_box);
    sigaction(SIGSEGV, &(struct sigaction){.sa_sigaction = swap_bank, .sa_flags = SA_SIGINFO}, 0);
    result = ((u32 (*)(void))(target | 1))();
    CHECK_THAT(swaps > 2);
    return result;
}
