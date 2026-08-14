---
name: verification
description: Verify a code change with the narrowest executable check before broader validation.
---
Start with the behavior or failure that motivated the change. Run the narrowest test that can falsify the implementation, repair local failures before widening scope, then finish with the relevant test suite and a source line-count check.