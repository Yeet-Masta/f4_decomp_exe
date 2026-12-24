// The few C runtime functions Clang calls where the game's compiler wrote the code out in place. tools/clang_exe.py links this file in with the source.
typedef unsigned long long size_t;
extern "C" {
int _fltused = 1;
size_t strlen(const char *s) { const char *p = s; while (*p) ++p; return (size_t)(p - s); }
size_t wcslen(const wchar_t *s) { const wchar_t *p = s; while (*p) ++p; return (size_t)(p - s); }
char *strcpy(char *d, const char *s) { char *r = d; while ((*d++ = *s++)) {} return r; }
float powf(float, float);
float exp2f(float x) { return powf(2.0f, x); }
int _purecall(void) { __debugbreak(); return 0; }
}
void terminate() { __debugbreak(); }
