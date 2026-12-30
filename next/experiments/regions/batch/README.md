# Shared dependency checks for four Qt commands

[По-русски](README.ru.md) · [Anonymous measurements](results/mac.json) · [Parent trial](../README.md)

See the [separate live comparison](LIVE.md) for complete lookups, traced
compilations on misses, output restoration and a fresh control for every result.

The shared implementation took a median **100.73 ms** to check four commands.
The original [direct.inspect](../direct.py) took **261.73 ms**. This measures
dependency validation on one warm, frozen Qt Creator sample. It says nothing
about a complete build, a cold disk or the effect of running commands in parallel.
The code does not supply compiler outputs to a build.

## Measured work

| Sequential checks per round | Original | Per command | Shared | Median paired shared / original | Shared faster |
|---|---:|---:|---:|---:|---:|
| Four current inputs | 261.73 ms | 300.44 ms | 100.73 ms | 0.335 | 12 of 12 |
| Three compatible ranges | 188.16 ms | 186.78 ms | 75.40 ms | 0.410 | 12 of 12 |

| Commands | Mode | stat | Negative stat | File reads | Bytes read |
|---|---|---:|---:|---:|---:|
| 4 | Original | 16,396 | 12,533 | 1,888 | 30,456,860 |
| 4 | Per command | 14,485 | 12,533 | 1,888 | 30,456,860 |
| 4 | Shared | 4,010 | 3,477 | 517 | 7,878,764 |
| 3 | Original | 12,321 | 9,422 | 1,418 | 22,876,260 |
| 3 | Per command | 10,888 | 9,422 | 1,418 | 22,876,260 |
| 3 | Shared | 3,992 | 3,464 | 512 | 7,845,403 |

The per-command and shared variants use [the same code](shared.py). The former
discards observations between commands. It saves some stat calls inside each
command but reads just as many files as the original. On this host the extra
bookkeeping did not consistently pay for itself until multiple commands shared
the lookup results.

The counters describe explicit Python calls. Each successful whole-file read
has one additional fstat. Repeated reads can hit the OS page cache. Negative
stat calls are included in the stat total. The series ran on macOS arm64 with
Python 3.15.2. Inputs came from the [assembly trial](../results/mac-direct.json)
targeting Linux. The machine was not isolated for benchmarking. Four-command
original samples ranged from 236.84 to 444.84 ms, so the precise ratio can vary.

## Method and limits

* [study.py](study.py) checks all nine manifests against their content hashes
  and binds four current input sets to the product and depfile hashes in the
  parent report. The first command uses the final body edit with the extra
  `+3`. The other three use the last header state. The archived directory had
  moved. The normal lookup correctly refused **all four** selected paths.
  The benchmark calls the dependency checker separately and never bypasses
  that refusal to restore a product.
* The second series uses only the three commands whose recorded masks accept
  a hypothetical edit from 311 to 619. That check is made in memory. Both
  timed series read the same unchanged files with value 311.
* The original, per-command and shared implementations run in each of the six
  possible orders twice. Timings include depfile parsing, filesystem checks,
  content hashing and fingerprint construction. Search log decoding, archive
  selection, counters, comparisons, compiler execution, output restoration
  and linking are outside the timing window. Each result must equal the original
  triple of selected bytes, ordered fingerprint and device/inode pair. The
  ratio is the median of within-round ratios.
* Each shared call starts with empty tables. It remembers results by exact path
  bytes in one working directory. ENOENT and ENOTDIR remain distinct. File
  summaries include the raw hash, presence of a timestamp macro and any
  same-size digest after UTF-8 BOM removal. Only the selected file needs its
  contents retained. Per-command roles, query order, alias positions, PCH
  rejection and dependency coverage remain local. Sharing never turns a
  dependency seen by another command into evidence for this one.

**The caller must freeze the entire tree.** Finish all edits before measuring.
Keep all inputs, negative lookups, symlinks, directories, permissions, toolchain,
credentials, working directory and mounts stable until completion. Start no
generators or concurrent writers. The explicit flag records that commitment.
It does not lock files. Rechecking before and after can catch drift but cannot
exclude a transient change. The tests demonstrate the stale result if private
state is deliberately kept across an edit. Shared state must be discarded
before any such change. Do not use this on a live build tree.

## Reproduce

From this directory, the archived report and synthetic tests need only Python
3.11 or later and the adjacent project scripts.

~~~sh
python3 -B test_batch.py
python3 -B verify_batch.py
~~~

For a new run, use an isolated, completed `trial.py --direct` tree, its
schema 2 JSON and a new output path outside that tree. Keep the dependency
paths and files available. The script validates current fingerprints and
refuses an incompatible snapshot.

~~~sh
python3 -B study.py /path/to/trial/build /path/to/new-report.json \
  --trial /path/to/direct.json --frozen --rounds 12
python3 -B verify_batch.py /path/to/new-report.json --trial /path/to/direct.json
~~~

The anonymous file contains aggregate counts, paired timings, script and
parent-report hashes. No local paths, filenames from lookup logs, source text,
user IDs, device numbers, inode numbers or products are exported. Verification
checks structure, count relationships, order, paired medians and provenance.
Repeating the measurement requires the private snapshot.
