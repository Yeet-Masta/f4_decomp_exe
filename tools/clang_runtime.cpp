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

// Small functions of the game that no source file has, for --data-only. f4new$ and an address is what goes in place of the code there, f4at$ is the game's own data.
extern "C" {
extern char NiRefObject_vtable[] __asm__("f4at$142c4cc38"), BSInputEventUser_vtable[] __asm__("f4at$142c5fba8");
extern volatile unsigned NiRefObject_uiObjects __asm__("f4at$145c08e70");
extern void **Scaleform_Memory_pGlobalHeap __asm__("f4at$146577eb0");
extern void (*bnet_deallocator)(void *) __asm__("f4at$1465a34c0");

void NiRefObject_dtor(char **self) __asm__("f4new$14005e870");
void NiRefObject_dtor(char **self) { *self = NiRefObject_vtable; __atomic_sub_fetch(&NiRefObject_uiObjects, 1, __ATOMIC_SEQ_CST); }
void BSInputEventUser_dtor(char **self) __asm__("f4new$1401df760");
void BSInputEventUser_dtor(char **self) { *self = BSInputEventUser_vtable; }
extern char NiTArray_NiTransformController_vtable[] __asm__("f4at$142e23c08");
void NiTArray_NiTransformController_Deallocate(void *) __asm__("f4at$141c45c10");
void NiTArray_NiTransformController_dtor(char **self) __asm__("f4new$141c45780");
void NiTArray_NiTransformController_dtor(char **self) { *self = NiTArray_NiTransformController_vtable; NiTArray_NiTransformController_Deallocate(self[1]); }
struct ScaleformHeap { void **vtable; };
void Scaleform_String_dtor(size_t *self) __asm__("f4new$140a086b0");
void Scaleform_String_dtor(size_t *self) {
    char *data = (char *)(*self & ~(size_t)3);   // the low bits say which heap it is from
    if (__atomic_sub_fetch((volatile int *)(data + 8), 1, __ATOMIC_SEQ_CST)) return;
    ScaleformHeap *heap = (ScaleformHeap *)Scaleform_Memory_pGlobalHeap; ((void (*)(ScaleformHeap *, void *))heap->vtable[12])(heap, data);
}
void bnet_deallocate_char(void *, void *p) __asm__("f4new$142599db0");
void bnet_deallocate_char(void *, void *p) { bnet_deallocator(p); }
void bnet_deallocate_wchar(void *, void *p) __asm__("f4new$1425b0e00");
void bnet_deallocate_wchar(void *, void *p) { bnet_deallocator(p); }

extern void *BSMaterialDB_pInstance __asm__("f4at$1458cf070");
void *BSMaterialDB_QInstance() __asm__("f4new$1400542a0");
void *BSMaterialDB_QInstance() { return BSMaterialDB_pInstance; }
// Scaleform's corners of a rectangle: x1, y1, x2, y2
unsigned *Rect_BottomLeft(const unsigned *r, unsigned *p) __asm__("f4new$1420fdaa0");
unsigned *Rect_BottomLeft(const unsigned *r, unsigned *p) { p[0] = r[0]; p[1] = r[3]; return p; }
unsigned *Rect_BottomRight(const unsigned *r, unsigned *p) __asm__("f4new$1420fdab0");
unsigned *Rect_BottomRight(const unsigned *r, unsigned *p) { p[0] = r[2]; p[1] = r[3]; return p; }
unsigned *Rect_TopLeft(const unsigned *r, unsigned *p) __asm__("f4new$14210ab90");
unsigned *Rect_TopLeft(const unsigned *r, unsigned *p) { p[0] = r[0]; p[1] = r[1]; return p; }
unsigned *Rect_TopRight(const unsigned *r, unsigned *p) __asm__("f4new$14210aba0");
unsigned *Rect_TopRight(const unsigned *r, unsigned *p) { p[0] = r[2]; p[1] = r[1]; return p; }

// __chkstk: touches every page of the rax bytes below the caller's stack pointer; changes no register
__attribute__((naked)) void f4_chkstk() __asm__("f4new$142936cc0");
__attribute__((naked)) void f4_chkstk() {
    __asm__("pushq %rcx\n pushq %rax\n leaq 24(%rsp), %rcx\n"
            "1: cmpq $0x1000, %rax\n jb 2f\n subq $0x1000, %rcx\n testb $0, (%rcx)\n subq $0x1000, %rax\n jmp 1b\n"
            "2: subq %rax, %rcx\n testb $0, (%rcx)\n popq %rax\n popq %rcx\n retq");
}
// __security_check_cookie: changes no register but rcx
__attribute__((naked)) void f4_check_cookie() __asm__("f4new$1429377c0");
__attribute__((naked)) void f4_check_cookie() {
    __asm__("cmpq \"f4at$1438cc190\"(%rip), %rcx\n jne 1f\n rolq $16, %rcx\n testw $-1, %cx\n jne 1f\n retq\n"
            "1: movl $2, %ecx\n int $0x29");
}
}
