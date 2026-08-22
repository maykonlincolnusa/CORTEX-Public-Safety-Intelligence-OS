# Security

The development topology is not a production security posture. Before processing live data, require TLS, network segmentation, OIDC, secret management, short token lifetimes, database encryption/backups, retention enforcement, an audit service, and independent security review.

Never commit `.env`. The Compose defaults are development-only and must be replaced for any non-local environment.
