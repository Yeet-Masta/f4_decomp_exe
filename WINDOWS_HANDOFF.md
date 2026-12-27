# Handoff: test the Clang build on a Windows PC

For an agent (or person) taking this over on Windows. **First goal: find out whether the Fallout 4 executable built with Clang starts and plays.** Second goal: fix what breaks.
The commands are for PowerShell. `<...>` is yours to fill in.

## Where things stand (27 December 2026)

- f4_decomp is the decompiled source of Fallout 4 1.10.163. This repository links it into an executable, with the game's data taken from the owner's own copy.
- With Clang 21, 269,736 of 269,826 functions compile. `tools/clang_exe.py --link` links 264,974 of them with `lld-link`; the other 4,852 keep the game's code.
- **No executable made with Clang has ever been started in the game, and none of this has run on a real Windows PC.** Under Wine, the small test program passes with the
  Windows builds of Python and LLVM. Outside the game, about half of the functions could be compared with the original; 567 behaved differently and are left out
  (`tools/clang_keep.json`).
- So expect a crash, perhaps before the first window. A crash with an address is a good result: it is what this test is for.

Read next: `README.md` here, and `decomp/clang/HANDOFF.md` (how the source is adapted, the reasons for each compiler flag, what to watch for).

## Rules

- Work on the branch `clang` in both repositories. Commit and push there only, never to `main`. No force-push. No pull request to the upstream project (`momusdigital`)
  unless the owner asks.
- **Never commit, upload or share** the game's executable, anything built from it, anything in `.local\`, crash dumps, game files, or Microsoft's compilers and
  headers. The repositories are public. Names and addresses that are in the source already are fine.
- Do not remove or work around copy protection. If the executable or Steam refuses, stop and ask the owner.
- Change nothing in the owner's real game folder or saves. Test in a copy.
- Do not break the original build: leave `decomp\src`, `decomp\include`, `decomp\build\units` and `decomp\tools` alone where a change in `decomp\clang` does the job. If the source needs an edit, put it
  behind `#ifdef __clang__`.
- No names, e-mail addresses or home-folder paths in files or commit messages.
- Report what you measured, and say what was not tested.

## What the owner has to provide

Ask for these before you start. Copy them over privately (USB stick or local network), not through a repository.

1. **`Fallout4.exe` 1.10.163 with plain code**, the one the earlier builds used. The tool checks it and stops if it is another one.
2. **A full installation of the game at 1.10.163**, executable and data. Steam installs a newer version by default; do not mix the two.
3. Optional: **`Fallout4_linked.exe`**, already built on the Linux PC. With it you can go straight to step 3 and build later.
4. Optional: the PDB for this version. The build does not need it.

## 1. Set up

You need 64-bit Windows, about 20 GB of free disk space besides the game, 16 GB of memory, and a processor with SSE4.1 and POPCNT. Install:

- Git, Python 3.10 or newer, 7-Zip
- LLVM 21 from the LLVM project's Windows installer (18 is the oldest that should work; only 21 was tested). It contains `clang-cl` and `lld-link`; let it add itself to PATH.

Open a new PowerShell and check:

```powershell
git --version; py --version; clang-cl --version; lld-link --version
```

Clone into a short path. Keep line endings as they are:

```powershell
git -c core.autocrlf=false -c core.longpaths=true clone -b clang --recurse-submodules https://github.com/Yeet-Masta/f4_decomp_exe.git C:\f4\exe
cd C:\f4\exe
git config core.autocrlf false; git config core.longpaths true
git -C decomp config core.autocrlf false; git -C decomp config core.longpaths true
git -C decomp checkout clang
git submodule status
```

The last line must not start with `+`. If it does, `decomp`'s branch has moved on since this was pinned: fine for work, but write down which commit you built.

Get the Visual C++ 2012 and Windows 8 SDK headers. The top of `decomp\tools\get_vs2012.py` has Microsoft's two download links; nothing gets installed:

```powershell
py decomp\tools\get_vs2012.py <VS2012.5.iso> <VS2012_WDX_ENU.iso> C:\f4\vs2012
$env:F4_MSVC_ROOT = 'C:\f4\vs2012'
```

Set `F4_MSVC_ROOT` again in every new PowerShell window. Then run the test that needs no game:

```powershell
py tools\test_clang_exe.py
```

It must print two lines that begin with `ok:`. **If it does not, fix that first**: nothing after it can be trusted.

## 2. Build

```powershell
py tools\clang_exe.py --link --image <path to Fallout4.exe> --keep tools\clang_keep.json --out .local\Fallout4_linked.exe
```

The first run compiles about 15,000 files: 8 minutes on a 32-thread PC, much longer on a small one. Later runs only link, about half a minute. If memory runs out, add `--jobs 8`.

Expected with Clang 21: **264,974 of 269,826 functions linked**. Another Clang version can differ a little. If it is thousands fewer, look at the reasons in `.local\clang\clang.json`
before testing.

Also build the second kind, which patches jumps into a copy of the executable instead of linking everything anew. It tells linking faults from code faults:

```powershell
py tools\clang_exe.py --image <path to Fallout4.exe> --keep tools\clang_keep.json --out .local\Fallout4_patched.exe
```

## 3. Test in the game

1. Make a copy of the whole game folder. Back up `Documents\My Games\Fallout4`, which holds saves and settings.
2. No mods, no F4SE: they look for the original code at its old addresses.
3. **Control:** in the copy, start the plain-code `Fallout4.exe` the owner gave you, with Steam running. It must reach the main menu and load a game. If it does not, the
   installation is the problem, not the build. Stop there and tell the owner.
4. Keep that file under another name in the copy, put `Fallout4_linked.exe` in its place as `Fallout4.exe`, and start it in exactly the same way.
5. Go as far as it gets, and note each stage: window, intro, main menu, new game, load a save, walk outside, fight, enter and leave a building, save, load that save, quit. Then 30 minutes of play.
6. If it fails, do the same with `Fallout4_patched.exe`.

| Linked | Patched | Meaning |
|---|---|---|
| works | works | Go on to longer play, then to "Afterwards" |
| fails | works | A fault in the linking: `tools\link_exe.py` |
| fails | fails | Most likely a function's code: step 4 |
| works | fails | A fault in the patching: `tools\clang_exe.py` |

If you can't operate the game yourself, give the owner the list above and ask for the stage it reached.

## 4. When it crashes

Get the address:

```powershell
Get-WinEvent -FilterHashtable @{LogName='Application'; Id=1000} -MaxEvents 5 | Where-Object Message -match 'Fallout4' | Format-List TimeCreated, Message
```

Note the exception code, the faulting module and the fault offset. When the module is `Fallout4.exe`, this names the function and its source file, and says whether it was Clang's code or the game's:

```powershell
py tools\where.py --exe .local\Fallout4_linked.exe <fault offset>
```

A debugger tells more, because the function that crashes is often not the one that is wrong. In WinDbg, take the call stack (`k`) and the registers (`r`), and give `where.py` all the
`Fallout4+0x...` offsets of the stack at once. If the executable closes without any event, start it from the debugger. Ask the owner before changing system-wide crash settings.

**Test a suspect** by giving that function back to the game. Use its address as `where.py` prints it, or part of a source path:

```powershell
py tools\clang_exe.py --link --image <path to Fallout4.exe> --keep tools\clang_keep.json --skip 0x1408c72a0 --out .local\try.exe
```

`--skip` can be given several times. If the crash goes away or moves, you have the function or something close to it.

**No suspect? Halve it.** `--half 0` and `--half 1` each switch over one half of the functions. Take the half that still crashes and add a digit: `00` or `01`, then `000` or `001`, and so on.
About 18 rounds lead to one function. If neither half crashes, two functions are wrong together: use `--only` and `--skip` with source folders (`--only src/game/ai`) instead. Keep a table of what
you tried, and test each executable twice when the crash is not reliable.

## 5. Fix it

Compare the function's source with how it is called. Likely causes, most likely first:

- **A type that is too small** on the stack: something it calls writes past its end.
- **A missing argument or result** that `decomp\clang\calls.py` did not see, above all in calls through a pointer or a virtual table, which it does not check.
- **Data taken to be aligned** that is not. The crash is then on an instruction such as `movaps`, often with a sound-looking address.
- **A `bool`** holding more than 0 and 1.
- **Undefined behaviour** the old compiler left alone: see `SAFE` in `decomp\clang\build.py`.
- **Floating point** with `/fp:fast`, for wrong behaviour rather than a crash.

One wrong function is often one of many of its kind. Look for the general cause and fix it in `decomp\clang\build.py` or `calls.py`. If only that function is affected and the cause stays
unknown, add its address to `tools\clang_keep.json`, and say so in the commit message.

After a fix: run `tools\test_clang_exe.py`, build, and test in the game again. A change in `decomp\clang` or `decomp\include` compiles everything again. `tools\compare_run.py`, which compares functions outside the
game, runs on Linux only: note which functions changed, so that it can be run there.

A change in `decomp\src`, `include` or `build\units` also needs the byte comparison with the original compiler, for the files it touches:

```powershell
py decomp\tools\build_and_match.py --image <path to Fallout4.exe> --only <part of the source path>
```

## 6. Commit

Use the identity of the earlier commits, a GitHub no-reply address. This copies it from the last commit into both clones:

```powershell
$n = git log -1 --format=%an; $e = git log -1 --format=%ae
git config user.name $n; git config user.email $e
git -C decomp config user.name $n; git -C decomp config user.email $e
```

Look at `$e` first: it must end in `users.noreply.github.com`. Commit and push `decomp` first, then this repository with the new `decomp` commit in it:

```powershell
git -C decomp add clang
git -C decomp commit -m "<what changed, with numbers>"
git -C decomp push origin clang
git add decomp tools README.md WINDOWS_HANDOFF.md
git status
git commit -m "<what changed, with numbers>"
git push origin clang
```

Before each push, check in `git status` and the diff that nothing from the list under "Rules" is in it. Someone may have pushed from the Linux PC: `git pull --rebase` first.

## What to report

- Commits of both repositories, the Clang version, the "functions linked" line, Windows version and graphics card.
- For the original, the linked and the patched executable: the last stage reached, and how often you tried.
- For each crash: exception code, module, offset, what `where.py` said, and the call stack if you have it.
- What you changed, and what you did not test.

Then update "Where things stand" here, "How far it is" in `README.md`, and `decomp\clang\HANDOFF.md`.

## Afterwards

Once it plays: the remaining 4,852 functions (reasons in `.local\clang\clang.json`; the largest group is 2,096 that need a name with no known address), then native Linux, which is work for the Linux PC.
