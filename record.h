// VM-owned extension metadata. A record has a fixed number of Ruby fields,
// initialized once. No field storage or VALUE crosses the native bridge.
typedef struct {
    size_t length;
    VALUE fields[];
} gruby_record;

static void record_mark(void *ptr) {
    gruby_record *record = ptr;
    if (record) {
        for (size_t i = 0; i < record->length; ++i) rb_gc_mark(record->fields[i]);
    }
}
static size_t record_size(const void *ptr) {
    const gruby_record *record = ptr;
    return record ? sizeof(*record) + record->length * sizeof(VALUE) : 0;
}
static const rb_data_type_t record_type = {
    .wrap_struct_name = "gruby/record",
    .function = {.dmark = record_mark, .dfree = RUBY_TYPED_DEFAULT_FREE, .dsize = record_size},
    // No state changes after initialization. CRuby traverses all marked
    // fields when checking deep shareability.
    .flags = RUBY_TYPED_FREE_IMMEDIATELY | RUBY_TYPED_FROZEN_SHAREABLE
};

static VALUE record_alloc(VALUE klass) {
    return TypedData_Wrap_Struct(klass, &record_type, NULL);
}

static gruby_record *record_get(VALUE self) {
    gruby_record *record;
    TypedData_Get_Struct(self, gruby_record, &record_type, record);
    return record;
}

static VALUE record_init(VALUE self, VALUE values) {
    Check_Type(values, T_ARRAY);
    size_t length = RARRAY_LEN(values);
    if (length > GRUBY_LIMIT / sizeof(VALUE)) rb_raise(rb_eArgError, "record too large");
    rb_check_frozen(self);
    if (record_get(self)) rb_raise(rb_eRuntimeError, "record already initialized");
    gruby_record *record = ruby_xmalloc(sizeof(*record) + length * sizeof(VALUE));
    record->length = length;
    for (size_t i = 0; i < length; ++i) record->fields[i] = RARRAY_AREF(values, i);
    RTYPEDDATA_DATA(self) = record;
    return self;
}

static VALUE record_field(VALUE self, VALUE index) {
    long i = NUM2LONG(index);
    gruby_record *record = record_get(self);
    if (!record || i < 0 || (size_t)i >= record->length) rb_raise(rb_eIndexError, "invalid record field");
    return record->fields[i];
}

static VALUE record_fields(VALUE self) {
    gruby_record *record = record_get(self);
    return record ? rb_ary_new_from_values(record->length, record->fields) : Qnil;
}

static VALUE record_copy(VALUE self, VALUE other) {
    if (self == other) return self;
    VALUE fields = record_fields(other);
    return NIL_P(fields) ? self : record_init(self, fields);
}

static void register_record(VALUE ext) {
    VALUE klass = rb_define_class_under(ext, "Record", rb_cObject);
    rb_define_alloc_func(klass, record_alloc);
    rb_define_private_method(klass, "__record_init", record_init, 1);
    rb_define_private_method(klass, "__record_field", record_field, 1);
    rb_define_private_method(klass, "__record_fields", record_fields, 0);
    rb_define_private_method(klass, "initialize_copy", record_copy, 1);
}
