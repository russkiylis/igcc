"""Instrument only a separate copy of macro.cc, never the timed binaries."""
from hashlib import sha256

from build import BASE

FIELDS = """
requests base_lexed context_reads context_pops arg_lists arg_slots
arg_preexpansions arg_preexpanded_tokens arg_initial_bytes
plain_lists short_plain_lists empty_plain_lists tracked_lists
tracked_slots tracked_max_slots tracked_short_lists tracked_empty_lists
tracked_fresh tracked_buffer_bytes tracked_fresh_bytes tracked_metadata_bytes
tracked_location_bytes packed_bytes_model
""".split()


def instrument(src):
    if sha256(src.encode()).hexdigest() != BASE:
        raise ValueError("unexpected macro.cc")
    lines = src.splitlines(keepends=True)

    def before(n, code, expected):
        if expected not in lines[n-1]:
            raise ValueError(f"probe at {n} needs review")
        lines[n-1] = code+"\n"+lines[n-1]

    header = ("struct tally {\n  unsigned long long "+", ".join(FIELDS)+";\n"
              "  ~tally () {\n"
              + "".join('    fprintf (stderr, "'+key+'=%llu\\n", '+key+');\n' for key in FIELDS)
              + "  }\n};\nstatic tally igcc_meter;\n")
    before(30, header, "typedef struct macro_arg")
    before(2922, "  ++igcc_meter.requests;", "const cpp_token *result")
    before(2939, "          ++igcc_meter.base_lexed;", "_cpp_lex_token")
    before(2944, "          ++igcc_meter.context_reads;", "consume_next_token_from_context")
    before(2772, "  ++igcc_meter.context_pops;", "cpp_context *context")
    before(1182, "  ++igcc_meter.arg_lists; igcc_meter.arg_slots += argc;", "_cpp_get_buff")
    before(2699, """  ++igcc_meter.arg_preexpansions;
  igcc_meter.arg_initial_bytes += capacity * (sizeof (const cpp_token *)
                                           + (track_macro_exp_p ? sizeof (location_t) : 0));""",
           "alloc_expanded_arg_mem")
    before(2729, "      ++igcc_meter.arg_preexpanded_tokens;", "expanded_count++")
    before(1515, """          ++igcc_meter.plain_lists;
          igcc_meter.short_plain_lists += tokens_count <= 8;
          igcc_meter.empty_plain_lists += tokens_count == 0;""", "track_macro_expansion")
    # See _cpp_get_buff in lex.cc. It either allocates or unlinks precisely one
    # free buffer. No other operation can change the free list during that call.
    if "_cpp_get_buff" not in lines[2503]:
        raise ValueError("probe at 2504 needs review")
    lines[2503] = """  if (!virt_locs)
    return _cpp_get_buff (pfile, tokens_size);
  size_t before = 0, after = 0;
  for (_cpp_buff *f = pfile->free_buffs; f; f = f->next)
    ++before;
  _cpp_buff *b = _cpp_get_buff (pfile, tokens_size);
  for (_cpp_buff *f = pfile->free_buffs; f; f = f->next)
    ++after;
  if (before != after && before != after + 1)
    abort ();
  size_t size = b->limit - b->base;
  ++igcc_meter.tracked_lists;
  igcc_meter.tracked_slots += len;
  if (len > igcc_meter.tracked_max_slots)
    igcc_meter.tracked_max_slots = len;
  igcc_meter.tracked_short_lists += len <= 8;
  igcc_meter.tracked_empty_lists += len == 0;
  igcc_meter.tracked_fresh += before == after;
  igcc_meter.tracked_buffer_bytes += size;
  if (before == after)
    igcc_meter.tracked_fresh_bytes += size + sizeof (_cpp_buff);
  igcc_meter.tracked_location_bytes += locs_size * sizeof (location_t);
  igcc_meter.tracked_metadata_bytes += sizeof (macro_context);
  struct packed_header { _cpp_buff buffer; macro_context context; };
  igcc_meter.packed_bytes_model += sizeof (packed_header) + tokens_size + locs_size;
  return b;
"""
    return "".join(lines)
