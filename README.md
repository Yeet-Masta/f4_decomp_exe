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

The tools have been run on Linux with the compilers under Wine, and the executables were tested there under Proton. On Windows, `full_exe.py` has built the full
executable; one [report](https://github.com/momusdigital/f4_decomp_exe/issues/1) from Windows 11 with the GOG copy says it works and reaches the main menu.
`custom_exe.py` has not been tried there.

## Get it

    git clone --recurse-submodules https://github.com/Yeet-Masta/f4_decomp_exe.git
    cd f4_decomp_exe

## Build the full executable

    python3 tools/full_exe.py --image /path/to/your/Fallout4.exe

The first run compiles about 15,000 files, which took about 15 minutes with 18 jobs on a 22-thread Windows PC and takes much longer on a small one; the object files are kept, so
later runs take about a minute. It needs about 5 GB of free disk space and 16 GB of memory. It writes `.local/Fallout4_full.exe` and says how many
functions run from source and which keep the game's code, and why.
Of 269,826 functions in the source, 269,660 run from source. The other 166 match too, but keep the game's copy for a practical reason: 112 describe their
exception clean-up differently from the game, and 54 are too short for a jump. With the GOG copy of the game one more keeps its
own code: `0x1425b1870` returns another constant there. This tool builds the source as committed; for your own changes use the next one.

## Build one with your changes

Edit the source in `decomp/`: a function's body in `src/`, or a header in `include/`. Then:

    python3 tools/custom_exe.py --image /path/to/your/Fallout4.exe

It lists the functions that changed and writes `.local/Fallout4_custom.exe`. When something is wrong it says what and writes nothing. To go back to the
original code, undo your edits in `decomp/` (`git -C decomp checkout .`).

## Build with Clang

    python3 tools/clang_exe.py --image /path/to/your/Fallout4.exe

On Windows write `py` instead of `python3`. It writes `.local/Fallout4_clang.exe`. It needs:

- Clang 18 or newer: `apt install clang llvm` on Ubuntu, or the LLVM installer on Windows (`--clang` names it when it is not found). Tested with Clang 21.
- The headers of Visual C++ 2012 and the Windows 8 SDK, unpacked with `decomp/tools/get_vs2012.py`, and `F4_MSVC_ROOT` set to that folder. None of Microsoft's
  programs run.
- The branch `clang` of this repository, whose `decomp/` is f4_decomp's branch `clang`:
  `git clone -b clang --recurse-submodules https://github.com/Yeet-Masta/f4_decomp_exe.git`.
- A processor with SSE4.1 and POPCNT.
- Your own `Fallout4.exe` 1.10.163 with plain code, as above.

**The result is a Windows program on both systems.** On Linux it runs under Proton, like the game itself. It is not a native Linux game: the source calls
Direct3D 11, XAudio2 and the Windows API, and the game's data comes from your own executable.

**How far it is.** With Clang 21, all 269,826 functions of the source compile. With `--link --data-only` (below) the executable has the game's data and none of its code:
269,808 functions come from Clang, 18 are left out because nothing calls them any more. A save in Sanctuary loads on Windows and its dialogue scene is drawn. Walking,
shooting, the Pip-Boy, quicksave and quickload work; fights and other places have not been tried. About 70 functions behave differently in the comparison below. Compiling everything takes about 5 minutes on a 22-thread PC, linking about 90 seconds.

**Your own changes** go in the same way: edit `decomp/`, run the command again. Only files that changed are compiled again; a changed header means all of them.

**Link it like an ordinary program** with `--link`:

    python3 tools/clang_exe.py --link --image /path/to/your/Fallout4.exe

This needs `lld-link` as well (`apt install lld` on Ubuntu; part of the LLVM installer on Windows). Nothing is patched here: `tools/link_exe.py` turns your executable
into one object file, `game.obj`, with the game's data and the code that is not built from source, and `lld-link` links it with an object file for each source
file. The data is needed because the source has the game's code only: no strings, class tables or starting values of variables. Every reference
goes by the address the function or variable has in the game, since files name the same thing differently. The object files are in `.local/clang/link/`; `game.obj` holds
the game's data and code, so it stays on your PC like the executable.

**With the game's data only**, add `--data-only`. Then none of the game's code goes in. Every pointer to a function in the data leads to the new function. What the original
compiler and linker made by themselves is written anew: steps from a base class back to the whole object, and calls to imported functions. A few small functions that no source
file has are in `tools/clang_runtime.cpp`. The place of the old code stays empty and cannot run, so anything that still went there would stop at once. When something has no
replacement the tool lists the addresses and makes no executable. No PDB is needed: the names it had are in f4_decomp's `clang/pdb_names.json`.

**What keeps the game's own code.** A function does when Clang does not take its source, when something it uses has no known address, when there is no room
for the jump, or when a call lacks an argument or result that could not be worked out. The source often leaves such things out of its declarations; the original compiler's
code hid that because the values were still in their registers. f4_decomp's `clang/calls.py` adds them (its `clang/HANDOFF.md` says how), and marks the few
calls where it can't. `.local/clang/clang.json` lists every function that keeps the game's code, with the reason.

`--pdb FILE` takes the names in a PDB for this version of the game, if you have one, and links a few hundred functions more. `--check` instead of `--image`
links everything without a copy of the game and counts.

**Look for functions that behave differently** (Linux, or Windows with WSL):

    python3 tools/compare_run.py --image /path/to/your/Fallout4.exe --new .local/Fallout4_clang.exe
    cp .local/clang/compare.json different.json
    python3 tools/clang_exe.py --image /path/to/your/Fallout4.exe --keep different.json

The first command runs each function in both versions with the same made-up memory and arguments and compares what it returns and writes. The last one
leaves the game's code wherever that differed. It is a hint and not proof: about half of the functions stop early without the running game and are not tested,
and made-up input can be something the game never passes.

**To find a function that breaks something in the game**, switch over fewer of them:

    python3 tools/clang_exe.py --image ... --half 0          one half of the functions; then 00 or 01, and so on
    python3 tools/clang_exe.py --image ... --only src/game/ai     only files or addresses with this text; --skip leaves some out

`tools/test_clang_exe.py` tests the tool without the game, on a small program that stands in for it (needs `lld-link`, and Wine on Linux).

**When it crashes**, `python3 tools/where.py --exe .local/Fallout4_clang.exe <offset>` names the function at a crash address. `tools/clang_keep.json` is a ready list for `--keep`: the
567 functions that behaved differently with Clang 21. [WINDOWS_HANDOFF.md](WINDOWS_HANDOFF.md) goes through a test on a Windows PC step by step.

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
