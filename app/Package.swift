// swift-tools-version:5.9
// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0
import PackageDescription

let package = Package(
    name: "PitTools",
    platforms: [.macOS(.v13)],
    targets: [.executableTarget(name: "PitTools")]
)
