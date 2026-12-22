#!/bin/sh
# Prepares a GitHub runner to sign the app with a Developer ID certificate and to
# have Apple check it. Does nothing if the secrets are not set. See docs/releasing.md.
#
# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
set -eu
if [ -z "${CERTIFICATE:-}" ]; then
    echo "There is no signing certificate, so macOS will ask people to allow the app."
    exit 0
fi

# A keychain of its own, which goes away with the runner
keychain=$RUNNER_TEMP/signing.keychain-db
password=$(uuidgen)
security create-keychain -p "$password" "$keychain"
security set-keychain-settings -lut 7200 "$keychain"
security unlock-keychain -p "$password" "$keychain"
printf '%s' "$CERTIFICATE" | base64 --decode > "$RUNNER_TEMP/certificate.p12"
security import "$RUNNER_TEMP/certificate.p12" -P "$CERTIFICATE_PASSWORD" -k "$keychain" -T /usr/bin/codesign
rm "$RUNNER_TEMP/certificate.p12"
security set-key-partition-list -S apple-tool:,apple: -k "$password" "$keychain" >/dev/null
security list-keychains -d user -s "$keychain" login.keychain-db

identity=$(security find-identity -v -p codesigning "$keychain" | sed -n 's/.*"\(Developer ID Application: .*\)"/\1/p' | head -1)
if [ -z "$identity" ]; then
    echo "The certificate is not a Developer ID Application certificate." >&2
    exit 1
fi
printf '%s\n' "$KEY" > "$RUNNER_TEMP/notary.p8"
{
    echo "SIGN_IDENTITY=$identity"
    echo "NOTARY_KEY=$RUNNER_TEMP/notary.p8"
    echo "NOTARY_KEY_ID=$KEY_ID"
    echo "NOTARY_ISSUER=$ISSUER"
} >> "$GITHUB_ENV"
echo "Signing as $identity"
