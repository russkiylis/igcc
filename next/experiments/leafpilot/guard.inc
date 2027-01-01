  /* In the innermost open class, complete_type cannot instantiate the
     main variant and currently_open_class cannot select another class.
     Without bases, a miss in both lists rules out both bindings.  Never
     reuse this answer across declarations.  */
  if (class_type == current_class_type
      && TYPE_BEING_DEFINED (class_type)
      && !COMPLETE_TYPE_P (class_type)
      && TYPE_MAIN_VARIANT (class_type) == class_type
      && TYPE_BINFO (class_type)
      && BINFO_TYPE (TYPE_BINFO (class_type)) == class_type
      && !BINFO_N_BASE_BINFOS (TYPE_BINFO (class_type))
      && !modules_p ()
      && !IDENTIFIER_CONV_OP_P (name))
    {
      tree f;
      for (f = TYPE_FIELDS (class_type); f; f = DECL_CHAIN (f))
        if (DECL_NAME (f) == name
            || (TREE_CODE (f) == FIELD_DECL && ANON_AGGR_TYPE_P (TREE_TYPE (f))))
          break;
      if (!f)
        {
          vec<tree, va_gc> *mv = CLASSTYPE_MEMBER_VEC (class_type);
          if (!mv || !member_vec_linear_search (mv, name))
            return nullptr;
        }
    }
