// Runs the game's own functions and the ones that replaced them on the same made-up input and compares what they return and write. Used by compare_run.py.
// Both versions sit at the game's address, one per child process, with the same data. Nothing of Windows is there: a function that needs it stops, and says nothing.
#define _GNU_SOURCE
#include <fcntl.h>
#include <math.h>
#include <setjmp.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/time.h>
#include <sys/wait.h>
#include <ucontext.h>
#include <unistd.h>
#include <strings.h>
#define MS __attribute__((ms_abi))
typedef uint64_t u64; typedef uint32_t u32;
enum { TRIALS = 8, SCRATCH = 0x10000, STACK = 0x200000, KEEP = 0x4000 };
#define BASE 0x140000000ull
#define PLACE 0x200000000ull   // the made-up memory
#define TEB 0x210000000ull
#define HEAP 0x220000000ull
#define STACKS 0x230000000ull
typedef struct { u32 state, signal; u64 rax, fault, rip; double x; float f[4]; unsigned char memory[KEEP]; } Result;
static int patience = 30000; static Result *out; static sigjmp_buf back; static volatile u64 fault_at, fault_rip; static u64 *heap_top;
static u64 seed; static u64 rnd(void) { seed ^= seed << 13; seed ^= seed >> 7; seed ^= seed << 17; return seed; }
static void on_signal(int s, siginfo_t *i, void *c) { fault_at = s == SIGSEGV ? (u64)i->si_addr : ((ucontext_t *)c)->uc_mcontext.gregs[REG_RIP]; fault_rip = ((ucontext_t *)c)->uc_mcontext.gregs[REG_RIP]; if (fault_rip < BASE) { u64 *sp = (u64 *)((ucontext_t *)c)->uc_mcontext.gregs[REG_RSP]; if ((u64)sp >= STACKS && (u64)sp < STACKS + STACK) fault_rip = *sp; }   // a call to nowhere: who made it
    siglongjmp(back, s); }

__asm__(".globl call_it\ncall_it:\n push %rbx\n push %rbp\n push %r12\n push %r13\n push %r14\n push %r15\n mov %rsp,%rbx\n mov %rdi,%r11\n mov %rsi,%r12\n mov %rcx,%r13\n mov %rdx,%rsp\n"
        " .set i,4\n .rept 8\n mov 8*i(%r12),%r10\n mov %r10,8*i(%rsp)\n .set i,i+1\n .endr\n"
        " mov 0(%r12),%rcx\n mov 8(%r12),%rdx\n mov 16(%r12),%r8\n mov 24(%r12),%r9\n movups 96(%r12),%xmm0\n movups 112(%r12),%xmm1\n movups 128(%r12),%xmm2\n movups 144(%r12),%xmm3\n"
        " mov 160(%r12),%rax\n mov %rax,%r10\n movups 160(%r12),%xmm4\n movups 160(%r12),%xmm5\n call *%r11\n movups %xmm0,(%r13)\n cld\n mov %rbx,%rsp\n pop %r15\n pop %r14\n pop %r13\n pop %r12\n pop %rbp\n pop %rbx\n ret\n");
u64 call_it(u64 function, void *arguments, u64 stack, void *xmm);

// the few imports a plain computation needs
MS static void *w_memcpy(void *a, const void *b, u64 n) { return memmove(a, b, n); } MS static void *w_memset(void *a, int c, u64 n) { return memset(a, c, n); } MS static int w_memcmp(const void *a, const void *b, u64 n) { int r = memcmp(a, b, n); return (r > 0) - (r < 0); }
MS static u64 w_strlen(const char *a) { return strlen(a); } MS static int w_strcmp(const char *a, const char *b) { int r = strcmp(a, b); return (r > 0) - (r < 0); } MS static int w_strncmp(const char *a, const char *b, u64 n) { int r = strncmp(a, b, n); return (r > 0) - (r < 0); }
MS static int w_stricmp(const char *a, const char *b) { int r = strcasecmp(a, b); return (r > 0) - (r < 0); } MS static int w_strnicmp(const char *a, const char *b, u64 n) { int r = strncasecmp(a, b, n); return (r > 0) - (r < 0); }
MS static char *w_strchr(const char *a, int c) { return strchr(a, c); } MS static char *w_strrchr(const char *a, int c) { return strrchr(a, c); } MS static char *w_strstr(const char *a, const char *b) { return strstr(a, b); } MS static void *w_memchr(const void *a, int c, u64 n) { return memchr(a, c, n); }
MS static void *w_malloc(u64 n) { u64 r = (*heap_top + 15) & ~15ull; if (n > 0x1000000) return 0; *heap_top = r + n; return (void *)r; } MS static void *w_aligned(u64 n, u64 a) { *heap_top = (*heap_top + a - 1) & ~(a - 1); return w_malloc(n); } MS static u64 w_nothing(void) { return 0; } MS static u64 w_one(void) { return 1; }
MS static int w_tolower(int c) { return c >= 'A' && c <= 'Z' ? c + 32 : c; } MS static int w_toupper(int c) { return c >= 'a' && c <= 'z' ? c - 32 : c; }
#define F1(n) MS static float w_##n(float a) { return n(a); }
#define D1(n) MS static double w_##n(double a) { return n(a); }
#define F2(n) MS static float w_##n(float a, float b) { return n(a, b); }
#define D2(n) MS static double w_##n(double a, double b) { return n(a, b); }
F1(sinf) F1(cosf) F1(tanf) F1(asinf) F1(acosf) F1(atanf) F1(sqrtf) F1(floorf) F1(ceilf) F1(expf) F1(logf) F1(log10f) D1(sin) D1(cos) D1(tan) D1(asin) D1(acos) D1(atan) D1(sqrt) D1(floor) D1(ceil) D1(exp) D1(log) D1(log10) F2(powf) F2(fmodf) F2(atan2f) D2(pow) D2(fmod) D2(atan2)
#define E(n) {#n, w_##n}
static const struct { const char *name; void *f; } IMPORTS[] = {{"memcpy", w_memcpy}, {"memmove", w_memcpy}, E(memset), E(memcmp), E(strlen), E(strcmp), E(strncmp), {"_stricmp", w_stricmp}, {"_strnicmp", w_strnicmp}, E(strchr), E(strrchr), E(strstr), E(memchr), E(malloc), E(tolower), E(toupper),
    {"free", w_nothing}, {"_aligned_malloc", w_aligned}, {"_aligned_free", w_nothing}, {"EnterCriticalSection", w_nothing}, {"LeaveCriticalSection", w_nothing}, {"InitializeCriticalSection", w_nothing}, {"DeleteCriticalSection", w_nothing}, {"GetCurrentThreadId", w_one}, {"Sleep", w_nothing}, {"?_Orphan_all@_Container_base0@std@@QEAAXXZ", w_nothing}, {"OutputDebugStringA", w_nothing},
    E(sinf), E(cosf), E(tanf), E(asinf), E(acosf), E(atanf), E(sqrtf), E(floorf), E(ceilf), E(expf), E(logf), E(log10f), E(sin), E(cos), E(tan), E(asin), E(acos), E(atan), E(sqrt), E(floor), E(ceil), E(exp), E(log), E(log10), E(powf), E(fmodf), E(atan2f), E(pow), E(fmod), E(atan2)};

static void map(const char *file, u64 at, u64 size) { int f = open(file, O_RDONLY); if (f < 0 || mmap((void *)at, size, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_FIXED, f, 0) != (void *)at) { perror(file); _exit(2); } close(f); }
static u64 value(int kind) {
    u64 r = rnd(); static const float nice[] = {0, 1, -1, .5f, 2, 100, -3.25f, .001f}; float f = nice[r >> 8 & 7]; u32 b;
    switch (kind) { case 0: return 0; case 1: return r >> 8 & 7; case 2: case 3: case 4: return PLACE + 0x1000 + (r >> 8 & 0x3ff0); case 5: memcpy(&b, &f, 4); return b | (u64)b << 32; case 6: return r; default: return r >> 8 & 0xff; }
}
static char flags[16];   // '1': an argument that is 0 or 1
static void child(int new_code, unsigned char fill, const char *old_file, u64 old_size, u64 function, u64 number, u64 moved, const char *alone) {
    if (new_code == 2) { unsigned char keep[16]; memcpy(keep, (void *)moved, 16); map(alone, BASE, old_size); memcpy((void *)moved, keep, 16); function = moved; old_file = 0; }   // everything but this one function is the game's
    struct rlimit cpu = {8, 9}; setrlimit(RLIMIT_CPU, &cpu);   // for when the timer below is lost
    prctl(PR_SET_PDEATHSIG, SIGKILL); if (!new_code) map(old_file, BASE, old_size);
    static char alt[65536]; stack_t st = {.ss_sp = alt, .ss_size = sizeof alt}; sigaltstack(&st, 0); struct sigaction sa = {.sa_sigaction = on_signal, .sa_flags = SA_SIGINFO | SA_ONSTACK | SA_NODEFER}; int list[] = {SIGSEGV, SIGBUS, SIGILL, SIGFPE, SIGTRAP, SIGALRM}; for (int i = 0; i < 6; ++i) sigaction(list[i], &sa, 0);
    syscall(SYS_arch_prctl, 0x1001, TEB); void **places = (void **)PLACE;
    for (int t = 0; t < TRIALS; ++t) {
        Result *r = out + (new_code ? TRIALS : fill ? 2 * TRIALS : 0) + t; seed = (number * 8 + t + 1) * 0x9e3779b97f4a7c15ull;
        for (u64 i = 0; i < SCRATCH / 8; ++i) places[i] = (void *)value(t == 0 ? 0 : t == 1 ? 2 : t == 2 ? 5 : t == 3 ? 1 : rnd() % 8);
        u64 a[22]; a[20] = a[21] = fill * 0x0101010101010101ull;   // what is left over in a register is not a result either
        for (int i = 0; i < 12; ++i) a[i] = value(i < 1 || t < 3 && i < 4 ? 2 : rnd() % 8); for (int i = 1; i < 12 && flags[i - 1]; ++i) if (flags[i] == '1') a[i] &= 1; a[0] = PLACE + 0x1000 + 0x100 * t; float *x = (float *)(a + 12); for (int i = 0; i < 16; ++i) { u32 b = value(5); memcpy(x + i, &b, 4); }
        memset((void *)(STACKS + STACK - 0x8000), fill, 0x8000 - 256); *heap_top = HEAP + 64; r->state = 1; struct itimerval tv = {{0, 0}, {0, patience}}, no = {{0, 0}, {0, 0}}; setitimer(ITIMER_REAL, &tv, 0); int s = sigsetjmp(back, 1);
        if (!s) { r->rax = call_it(function, a, STACKS + STACK - 4096, r->f); setitimer(ITIMER_REAL, &no, 0); r->state = 2; }
        else { setitimer(ITIMER_REAL, &no, 0); r->state = 3; r->signal = s; r->fault = fault_at; r->rip = fault_rip; }
        memcpy(r->memory, (void *)(PLACE + 0x1000), KEEP);
    }
    _exit(0);
}
static int own_stack(u64 a, u64 b) { return a - STACKS < STACK && b - STACKS < STACK; }   // where a variable lies on the stack is up to the compiler
static int same(const unsigned char *a, const unsigned char *b, const unsigned char *again, u64 n, u64 *where) {   // floats may differ in the last places; again: the game's second result
    for (u64 i = 0; i + 4 <= n; i += 4) if (memcmp(a + i, b + i, 4)) {
        int sure = 0; for (int k = 0; k < 4; ++k) sure |= a[i + k] != b[i + k] && a[i + k] == again[i + k]; if (!sure) continue;
        u64 p, q; if (n > 8) { memcpy(&p, a + (i & ~7ull), 8); memcpy(&q, b + (i & ~7ull), 8); if (own_stack(p, q)) continue; }
        float x, y; memcpy(&x, a + i, 4); memcpy(&y, b + i, 4); if (isnan(x) && isnan(y)) continue; if (fabsf(x) > 1e-20f && fabsf(x) < 1e20f && fabsf(x - y) <= 1e-3f * fabsf(x) + 1e-5f) continue; if (fabsf(x) < 1e-5f && fabsf(y) < 1e-5f && (fabsf(x) > 1e-20f || x == 0) && (fabsf(y) > 1e-20f || y == 0)) continue;
        *where = i; return 0; }
    return 1;
}
static int sendfile_all(int to, int from, off_t *at, off_t size) { static char b[1 << 20]; ssize_t k = pread(from, b, sizeof b, *at); if (k <= 0 || write(to, b, k) != k) return 1; *at += k; return 0; }
static int copy(char *own, const char *from, int part, int count, void *slots_, off_t size) {
    struct { u64 at; void *to; } *slots = slots_; sprintf(own, "%s.%d", from, part); int o = open(own, O_RDWR | O_CREAT | O_TRUNC, 0600), s = open(from, O_RDONLY); off_t z = 0; if (o < 0 || s < 0) return 1;
    while (z < size) if (sendfile_all(o, s, &z, size)) return 1;
    for (int i = 0; i < count; ++i) if (pwrite(o, &slots[i].to, 8, slots[i].at - BASE) != 8) return 1;
    close(o); close(s); return 0; }
int main(int n, char **v) {   // new.img old.img imports.txt functions.txt part parts alone.img
    struct stat a, b; if (n < 8 || stat(v[1], &a) || stat(v[2], &b)) return 2; int part = atoi(v[5]), parts = atoi(v[6]); map(v[1], BASE, a.st_size);
    u64 areas[][2] = {{PLACE, SCRATCH}, {TEB, 0x10000}, {HEAP, 0x4000000}, {STACKS, STACK}}; for (int i = 0; i < 4; ++i) mmap((void *)areas[i][0], areas[i][1], PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED | MAP_NORESERVE, -1, 0);
    heap_top = (u64 *)HEAP; out = mmap(0, sizeof(Result) * TRIALS * 3, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0); char line[512], name[400]; u64 at, size, where, moved; char type;
    FILE *f = fopen(v[3], "r"); static struct { u64 at; void *to; } slots[4000]; int count = 0; u64 tls = 0, tls_size = 0;
    while (fgets(line, sizeof line, f)) if (sscanf(line, "tls %lx %lx", &at, &size) == 2) tls = at, tls_size = size; else if (sscanf(line, "%lx %399s", &at, name) == 2) { void *to = 0; for (u64 i = 0; i < sizeof IMPORTS / sizeof *IMPORTS; ++i) if (!strcmp(IMPORTS[i].name, name)) to = IMPORTS[i].f; slots[count].at = at; slots[count++].to = to ? to : (void *)(0x1000 + 16 * (u64)count); }
    fclose(f);
    memcpy((void *)(TEB + 0x1000), (void *)tls, tls_size); *(u64 *)(TEB + 0x58) = TEB + 0x800; *(u64 *)(TEB + 0x800) = TEB + 0x1000; *(u64 *)(TEB + 0x30) = TEB;
    // the import table lies in what both children see; the old image replaces it, so its file has these values already
    for (int i = 0; i < count; ++i) *(void **)slots[i].at = slots[i].to;
    char own[600], alone[600]; if (copy(own, v[2], part, count, slots, b.st_size) || copy(alone, v[7], part, count, slots, a.st_size)) return 2;
    f = fopen(v[4], "r"); u64 number = 0;
    while (fgets(line, sizeof line, f)) { if (sscanf(line, "%lx %c %lx %15s", &at, &type, &moved, flags) != 4 || number++ % parts != (u64)part) continue;
        for (int round = 0; round < 2; ++round) { patience = round ? 500000 : 30000;   // a loop over millions of elements needs its time
        // the game's version runs twice, with something else in the unused stack and registers: where its own results differ then, it hands on what nobody set (or the time)
        memset(out, 0, sizeof(Result) * TRIALS * 3); pid_t p[3]; for (int k = 0; k < 3; ++k) if (!(p[k] = fork())) child(k == 2 ? 0 : k && round ? 2 : k, k == 2 ? 0xa5 : 0, own, k == 1 && round ? a.st_size : b.st_size, at, at, moved, alone);
        for (int k = 0; k < 3; ++k) waitpid(p[k], 0, 0);
        int good = 0, bad = 0; const char *what = ""; int trial = 0; u64 x = 0, y = 0; where = 0;
        for (int t = 0; t < TRIALS && !bad; ++t) { Result *o = out + t, *w = out + TRIALS + t, *o2 = out + 2 * TRIALS + t; if (o->state != 2 || o2->state != 2) break;   // after a fault the program's own data may differ
            trial = t; if (w->state != 2) { bad = 1; what = w->signal == SIGALRM ? "hangs" : w->signal ? "faults" : "dies"; x = w->fault; y = w->rip; break; }
            u64 mask = type == '1' ? 0xff : type == '2' ? 0xffff : type == '4' ? 0xffffffff : type == '8' ? ~0ull : 0;
            u64 left = o->rax & mask, right = w->rax & mask; if (type == 'b') left = !!(o->rax & 0xff), right = !!(w->rax & 0xff);   // any byte but 0 is true
            for (int k = 0; k < 8; ++k) if ((o->rax ^ o2->rax) >> 8 * k & 0xff) left &= ~(0xffull << 8 * k), right &= ~(0xffull << 8 * k);
            if (left != right && !own_stack(left, right)) { bad = 1; what = "returns"; x = left; y = right; }
            else if (type == 'f' && !same((void *)o->f, (void *)w->f, (void *)o2->f, 4, &where)) { bad = 1; what = "returns-float"; memcpy(&x, o->f, 4); memcpy(&y, w->f, 4); }
            else if (!same(o->memory, w->memory, o2->memory, KEEP, &where)) { bad = 1; what = "writes"; memcpy(&x, o->memory + where, 4); memcpy(&y, w->memory + where, 4); where -= 0x100 * t; }
            else ++good; }
        printf("%d %lx %d %s %d %lx %lx %lx\n", round, at, good, bad ? what : "-", trial, where, x, y); if (!bad) break; } }
    unlink(own); unlink(alone); return 0;
}
