# Fallout 4 decompilation: custom exe

Tools that build a Fallout 4 executable on your own machine, from the source in [f4_decomp](https://github.com/Yeet-Masta/f4_decomp) and your own copy
of the game:

- `tools/full_exe.py` builds one that runs the whole decompiled source.
- `tools/custom_exe.py` builds one with your own changes to the game's code.
- `tools/clang_exe.py` builds one from the source compiled with Clang, on Windows or Linux, without Microsoft's compilers and without Wine. New, and not
  started in the game yet.

- **Kept apart on purpose.** f4_decomp holds source code only and proves that it matches the original. Building an executable lives here.
- **Nothing of the game is here.** No executables, no game files, no game data. Everything the build needs from the game is read from your own copy,
  and what it produces stays in the git-ignored `.local/` folder. **Never share the executable it writes: it holds the game's code.**
- **No copy-protection removal.** The tool needs an executable with plain code from your own copy and contains nothing to produce one.
- **You need the game.** You need your own legally obtained copy of Fallout 4 for PC, with its executable at version 1.10.163.

## How it works

**The full executable.** Every file of the source is compiled and all of it is linked with Microsoft's linker, next to the game's own data at its own
addresses. Each function in the result is compared with the game: its code, and where every reference leads. Then the linked code is added at the end of a
copy of your executable, and the game's version of each function is replaced by a jump to the one built from source.

**A custom executable.** You edit the source and run one command. The tool compiles every file your edits can affect twice, as it was and as it is now, and
finds the functions that came out different. Only those go into new space at the end, with a jump at the old address. Everything else stays your
game's own, so nothing else moves.

**How finished it is.** It starts, loads saves, fights, travels and saves under Proton on Linux, and an exe with an edited function showed the edit in the game.
It is not proven stable: in our tests, which jump between places with console commands, three runs of the full executable crashed while loading a new area.
Two of those we could trace, both to the loading of a quest's dialogue. We could not make the original game crash the same way, and we have not found the
cause. Every function that runs from source was compared with the game, its references, constants and exception data included. Keep a copy of your saves.

## What you need

- Python 3.10 or newer.
- Microsoft's Visual C++ 2012 Update 5, and for the few files that use them the 2010, 2008 and 2005 compilers. f4_decomp's
  [What you need](https://github.com/Yeet-Masta/f4_decomp#what-you-need) says how to unpack each from Microsoft's own packages, and which variables to set.
- `Fallout4.exe` 1.10.163 from your own copy, with plain code. It is checked first and never changed.

The tools have been run on Linux with the compilers under Wine. On Windows, `full_exe.py` has built the full
executable; that one has not been started yet, and `custom_exe.py` has not been tried there. The executables tested in the game were
built on Linux and ran under Proton.

## Get it

    git clone --recurse-submodules https://github.com/Yeet-Masta/f4_decomp_exe.git
    cd f4_decomp_exe

## Build the full executable

    python3 tools/full_exe.py --image /path/to/your/Fallout4.exe

The first run compiles about 15,000 files, which took about 15 minutes with 18 jobs on a 22-thread Windows PC and takes much longer on a small one; the object files are kept, so
later runs take about a minute. It needs about 5 GB of free disk space and 16 GB of memory. It writes `.local/Fallout4_full.exe` and says how many
functions run from source and which keep the game's code, and why.
Of 269,826 functions in the source, 269,660 run from source. The other 166 match too, but keep the game's copy for a practical reason: 112 describe their
exception clean-up differently from the game, and 54 are too short for a jump. This tool builds the source as committed; for your own changes use the next one.

## Build one with your changes

Edit the source in `decomp/`: a function's body in `src/`, or a header in `include/`. Then:

    python3 tools/custom_exe.py --image /path/to/your/Fallout4.exe

It lists the functions that changed and writes `.local/Fallout4_custom.exe`. When something is wrong it says what and writes nothing. To go back to the
original code, undo your edits in `decomp/` (`git -C decomp checkout .`).

## Build with Clang

    python3 tools/clang_exe.py --image /path/to/your/Fallout4.exe

On Windows write `py` instead of `python3`. It writes `.local/Fallout4_clang.exe`. It needs:

- Clang 18 or newer: `apt install clang` on Ubuntu, or the LLVM installer on Windows (`--clang` names it when it is not found). Tested with Clang 21.
- The headers of Visual C++ 2012 and the Windows 8 SDK, unpacked with `decomp/tools/get_vs2012.py`, and `F4_MSVC_ROOT` set to that folder. None of Microsoft's
  programs run.
- The branch `clang` of this repository, whose `decomp/` is f4_decomp's branch `clang`:
  `git clone -b clang --recurse-submodules https://github.com/Yeet-Masta/f4_decomp_exe.git`.
- A processor with SSE4.1 and POPCNT.
- Your own `Fallout4.exe` 1.10.163 with plain code, as above.

**The result is a Windows program on both systems.** On Linux it runs under Proton, like the game itself. It is not a native Linux game: the source calls
Direct3D 11, XAudio2 and the Windows API, and the game's data comes from your own executable.

**How far it is.** With Clang 21, 269,736 of the source's 269,826 functions compile and 267,376 link; that was measured without a copy of the game, so a few more
can drop out for lack of room for the jump. **No executable made this way has been started in the game yet.** Compiling everything took 6 minutes on a 32-thread
PC, linking under a minute. The Windows builds of Python and Clang were tried under Wine: the test program below passes, and a sample of 60 files came
out with the same code as on Linux. It has not been run on a real Windows PC.

**Your own changes** go in the same way: edit `decomp/`, run the command again. Only files that changed are compiled again; a changed header means all of them.

**It is not checked against the game.** Clang writes different code from the original compiler, so a byte comparison is impossible. A mistake in the
source that both compilers read differently shows only when the game runs. To find a function that breaks something, switch over fewer of them:

    python3 tools/clang_exe.py --image ... --half 0          one half of the functions; then 00 or 01, and so on
    python3 tools/clang_exe.py --image ... --only src/game/ai     only files or addresses with this text; --skip leaves some out

A function keeps the game's own code when Clang does not take its source, when something it uses has no known address, or when there is no room for the
jump. `.local/clang/clang.json` lists each with the reason. `--check` instead of `--image` links everything without a copy of the game and counts them.

`tools/test_clang_exe.py` tests the tool without the game, on a small program that stands in for it (needs `lld-link`, and Wine on Linux).

## Start it

Put the new executable in a **copy** of your game folder in place of `Fallout4.exe` and start the game as usual, with Steam running. Keep your original
file and back up your saves. Mods, F4SE and its plugins look for the original code at its old addresses, so they will probably not work with it.

## What to know about your own changes

- **Copies stay.** Where the game's compiler copied a small function into its callers, changing the function does not change those copies. Edit the
  callers too.
- **New names need an address.** Code you add can use whatever the same file already uses, any function or variable the source knows by one address, and
  anything named after its address (`FUN_<address>`, `DAT_<address>`). For anything else the tool asks you to add the address to the file's entry in
  `build/units/`.
- **Renamed or changed parameters.** The compiler's decorated name of a function changes with its name and parameters. Change the `symbol` in
  `build/units/` with it.
- **Very short functions** (under 5 bytes) can only be changed when there is unused space after them for the jump.
- **Some functions are refused**, mostly because their file refers to something with no known address.

## Reporting problems

Open an issue with your change (the edited source, never the executable), the command's output, the output of `git rev-parse HEAD` and
`git -C decomp rev-parse HEAD`, and what happened. **Do not attach** the executable, anything from `.local/`, memory dumps or game files.

Fixes to the game's source belong in f4_decomp, where a check proves that every function still matches. Fixes to this tool belong here.

## Legal

Fallout, Fallout 4, Bethesda, Bethesda Softworks, Bethesda Game Studios and ZeniMax are trademarks or registered trademarks of ZeniMax Media Inc.,
a Microsoft company, in the U.S. and/or other countries. All other trademarks belong to their respective holders. This project is not affiliated with or
endorsed by any of them.

You need your own legally obtained copy of the game, and you are responsible for following its licence terms and the law where you live.

If you hold rights in this material and want something changed or removed, write to contact@f4decomp.com. We will respond promptly and comply.

No licence is granted for this repository; see `LICENSE`.
