// The few C runtime functions Clang calls where the game's compiler wrote the code out in place. tools/clang_exe.py links this file in with the source.
typedef unsigned long long size_t;
extern "C" {
int _fltused = 1;
size_t strlen(const char *s) { const char *p = s; while (*p) ++p; return (size_t)(p - s); }
size_t wcslen(const wchar_t *s) { const wchar_t *p = s; while (*p) ++p; return (size_t)(p - s); }
char *strcpy(char *d, const char *s) { char *r = d; while ((*d++ = *s++)) {} return r; }
int wcscmp(const wchar_t *a, const wchar_t *b) { while (*a && *a == *b) ++a, ++b; return *a < *b ? -1 : *a > *b; }
char *strcat(char *d, const char *s) { strcpy(d + strlen(d), s); return d; }
int printf(const char *, ...);
int puts(const char *s) { return printf("%s\n", s); }   // Clang makes it from a printf whose text ends the line
// what the source declares and Visual C++ takes for its own instruction, by its name
long long f4_abs64(long long x) __asm__("_abs64");
long long f4_abs64(long long x) { return x < 0 ? -x : x; }
long f4_decrement(volatile long *p) __asm__("_InterlockedDecrement");
long f4_decrement(volatile long *p) { return __atomic_sub_fetch(p, 1, __ATOMIC_SEQ_CST); }
long f4_add(volatile long *p, long n) __asm__("_InterlockedExchangeAdd");
long f4_add(volatile long *p, long n) { return __atomic_fetch_add(p, n, __ATOMIC_SEQ_CST); }
float powf(float, float);
float cbrtf(float x) { return powf(x, 1.0f / 3.0f); }   // Clang makes it from this powf
float exp2f(float x) { return powf(2.0f, x); }
int _purecall(void) { __debugbreak(); return 0; }
}
void terminate() { __debugbreak(); }
