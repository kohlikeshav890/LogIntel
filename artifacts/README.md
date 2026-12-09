# Generated model artifacts

Store trusted local training bundles in a versioned directory under an external local artifact root, such as `%LOCALAPPDATA%\LogIntel\artifacts` on Windows. The version identifies an immutable model, fitted transforms and template vocabulary, ordered feature schema, score semantics, decision threshold, and explainer configuration. Include a manifest with dataset checksum, split identifiers, dependency versions, and an evaluation report reference.

The artifact loader and bundle format are planned. Git tracks this guide and ignores generated artifact contents.
