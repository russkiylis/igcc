// SPDX-License-Identifier: GPL-3.0-or-later
// Only in the diagnostic build. Log integer operands on the way into GCC
// and just before expansion. No location wrappers are modified in place.
void operand(FILE *out,tree value) {
    auto type=TREE_TYPE(value);
    fprintf(out," %u%c:",unsigned(TYPE_PRECISION(type)),TYPE_UNSIGNED(type)?'u':'s');
    STRIP_ANY_LOCATION_WRAPPER(value);
    if (TREE_CODE(value)!=INTEGER_CST)
        fputs(get_tree_code_name(TREE_CODE(value)),out);
    else if (tree_fits_shwi_p(value))
        fprintf(out,"#%lld",(long long)tree_to_shwi(value));
    else
        fputs("#wide",out);
}

void record(char pass,unsigned uid,expanded_location p,tree_code code,tree lhs,tree rhs) {
    auto stream=open_file("bounds","a");
    fprintf(stream,"%c %u %d %d %s",pass,uid,p.line,p.column,get_tree_code_name(code));
    operand(stream,lhs);
    operand(stream,rhs);
    fputc('\n',stream);
    check(!ferror(stream) && !fclose(stream),"record operands");
}
