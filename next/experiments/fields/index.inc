// SPDX-License-Identifier: GPL-3.0-or-later
// Experiment for cc1plus. The index is never a GGC root and never dereferences
// any stored addresses. Matching the key alone cannot rule out in-place edits.
namespace {
struct igcc_class_observation
{
  unsigned long long requests, eligible, admitted, hits, visits, avoided;
  unsigned long long fields, saved_fields, unproven, negative, conflict, max_length;
};
static igcc_class_observation igcc_class_stats;

struct igcc_class_key
{
  size_t record, fields, size, bytes;
  unsigned uid;

  bool matches (const igcc_class_key &other) const
  {
    return record == other.record && uid == other.uid && fields == other.fields
           && size == other.size && bytes == other.bytes;
  }
};

static igcc_class_key igcc_recent_classes[4096];

static void
igcc_print_fields ()
{
  const igcc_class_observation &s = igcc_class_stats;
  fprintf (stderr,
           "igcc-fields %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu\n",
           s.requests, s.eligible, s.admitted, s.hits, s.visits, s.avoided,
           s.fields, s.saved_fields, s.unproven, s.negative, s.conflict, s.max_length);
}

struct igcc_class_policy { unsigned slots; bool verify; };

static igcc_class_policy
igcc_fields_config ()
{
  const char *s = getenv ("IGCC_EXPERIMENT_FIELDS");
  if (!s || !*s || !strcmp (s, "normal"))
    return {0, false};
  if (!strcmp (s, "last"))
    return {1, false};
  if (!strcmp (s, "small"))
    return {64, false};
  if (!strcmp (s, "large"))
    return {4096, false};
  if (!strcmp (s, "count") && !atexit (igcc_print_fields))
    return {4096, true};
  abort ();
}

static const igcc_class_policy igcc_fields_policy = igcc_fields_config ();

struct igcc_class_lookup
{
  igcc_class_key *slot = nullptr;
  igcc_class_key key {};
  bool hit = false;
  bool valid = false;
  unsigned n = 0;

  // Consider only complete record types with a C++ ODR marker. Exclude
  // function-specific calls, unresolved sizes and qualified unions.
  bool lookup (tree type, tree fn)
  {
    const auto &p = igcc_fields_policy;
    if (!p.slots)
      return false;
    if (p.verify)
      ++igcc_class_stats.requests;
    if (fn || TREE_CODE (type) == QUAL_UNION_TYPE || !TYPE_CXX_ODR_P (type)
        || !TYPE_FIELDS (type) || !constant (TYPE_SIZE (type))
        || !constant (TYPE_SIZE_UNIT (type)))
      return false;
    valid = true;
    key = {size_t (type), size_t (TYPE_FIELDS (type)), size_t (TYPE_SIZE (type)),
           size_t (TYPE_SIZE_UNIT (type)), TYPE_UID (type)};
    slot = &igcc_recent_classes[key.uid & (p.slots - 1)];
    hit = slot->matches (key);
    if (p.verify)
      {
        ++igcc_class_stats.eligible;
        igcc_class_stats.hits += hit;
        igcc_class_stats.conflict += !hit && slot->record != 0;
        // No short cut in the counter run. Execute GCC's real checks
        // and reject a hit as soon as any current field fails the proof.
        return false;
      }
    return hit;
  }

  static bool constant (tree x)
  {
    return x && TREE_CODE (x) == INTEGER_CST;
  }

  void visit (tree member)
  {
    if (igcc_fields_policy.verify)
      {
        ++n;
        ++igcc_class_stats.visits;
        igcc_class_stats.avoided += hit;
        if (n > igcc_class_stats.max_length)
          igcc_class_stats.max_length = n;
      }
    if (TREE_CODE (member) != FIELD_DECL)
      return;
    if (igcc_fields_policy.verify)
      {
        ++igcc_class_stats.fields;
        igcc_class_stats.saved_fields += hit;
      }
    if (valid
        && (!constant (DECL_FIELD_OFFSET (member)) || !constant (DECL_SIZE (member))
            || !constant (DECL_SIZE_UNIT (member))
            || TREE_CODE (TREE_TYPE (member)) == QUAL_UNION_TYPE))
      {
        valid = false;
        if (igcc_fields_policy.verify)
          {
            ++igcc_class_stats.unproven;
            if (hit)
              abort ();
          }
      }
  }

  void finish ()
  {
    if (!valid)
      return;
    if (igcc_fields_policy.verify)
      {
        ++igcc_class_stats.negative;
        igcc_class_stats.admitted += !hit;
      }
    *slot = key;
  }
};
} // namespace
