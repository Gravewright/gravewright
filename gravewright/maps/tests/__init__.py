# The Map Builder limits these tests were written against. Settings → Map Builder
# can raise them; the tests check how limits are enforced, not their defaults.
ORIGINAL_BUILDER_LIMITS = dict(BUILDER_MAX_CELLS=200, BUILDER_MAX_PIXELS=16_777_216, BUILDER_MAX_OBJECTS=2000,
                               BUILDER_MAX_NATIVE_OBJECTS=5000, BUILDER_MAX_ASSETS=256, BUILDER_MAX_LAYERS=32)
