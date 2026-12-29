// These specific nodes are unchanged by cp_fold. No callbacks for their
// children in *either* walker. Do not generalize to all declarations or
// constants: USING_DECL, PTRMEM_CST, VECTOR_CST and COMPLEX_CST are examples.
static inline bool
igcc_terminal_p (enum tree_code code)
{
  switch (code)
    {
    case VAR_DECL:
    case PARM_DECL:
    case RESULT_DECL:
    case FIELD_DECL:
    case FUNCTION_DECL:
    case INTEGER_CST:
    case REAL_CST:
    case FIXED_CST:
    case STRING_CST:
      return true;
    default:
      return false;
    }
}
