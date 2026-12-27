// Copyright 2026 Lance D'Souza
// Licensed under the Apache License, Version 2.0. See LICENSE.
// SPDX-License-Identifier: Apache-2.0

import AppKit
import SwiftUI

/// Where someone is on the way to signing in with GitHub.
enum SignIn: Equatable {
    case question               // whether they want to
    case waiting                // for GitHub to give a code
    case code(String, URL)      // which they type in on that page
    case done(String)           // the name of the account
    case problem(String)
}

extension AppModel {
    /// Who is signed in. Sharing results takes that, because GitHub takes nothing from people it does not know, and so does
    /// seeing those of others.
    var account: String? { sharing.account.string }

    /// The first time that the app opens, it asks. It does so again if GitHub does not know someone any more, but never twice before
    /// it is opened again. What the tool said just before the answer can still come in after it.
    func askToSignInOnce() {
        guard sharesResults == nil, signIn == nil, !hasAskedToSignIn else { return }
        hasAskedToSignIn = true
        signIn = .question
    }

    func askToSignIn() { signIn = .question }

    func useWithoutSigningIn() {
        shareResults(false)
        signIn = nil
    }

    func beginSignIn() {
        signIn = .waiting
        signInRun = quietly(["sign-in"], onEvent: { [weak self] event in
            guard let self else { return }
            if event.event.string == "sharing" { self.noteSharing(event) }
            guard self.signIn != nil, self.signIn != .question else { return }         // someone has changed their mind
            switch event.event.string {
            case "code":
                guard let page = event.page.string.flatMap({ URL(string: $0) }) else { return }
                self.signIn = .code(event.code.string ?? "", page)
            case "signed_in":
                self.signIn = .done(event.account.string ?? "")
                self.beginWithOthers(as: event.account.string ?? "")
            case "error": self.signIn = .problem((event.message.string ?? "").sentence)
            default: break
            }
        }, onEnd: { [weak self] in
            self?.signInRun = nil
            if self?.signIn == .waiting { self?.signIn = .problem("GitHub gave no code. Try again later.") }
        })
    }

    /// Closes it. As long as nobody has decided, that leads back to the question.
    func leaveSignIn() {
        if case .done? = signIn {
            signIn = nil
        } else {
            signInRun?.stop()
            signIn = sharesResults == nil ? .question : nil
        }
    }

    func copyAndOpen(_ code: String, _ page: URL) {
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(code, forType: .string)
        NSWorkspace.shared.open(page)
    }

    func askToSignOut() {
        let alert = NSAlert()
        alert.messageText = "Sign out of GitHub?"
        alert.informativeText = "Burnish then stops sharing your results, and no longer goes by what others have found. What you have "
            + "shared stays in the database, without your name, unless you have it deleted."
        alert.addButton(withTitle: "Sign Out")
        alert.addButton(withTitle: "Cancel")
        alert.addButton(withTitle: "Sign Out and Delete Them")
        let answer = alert.runModal()
        if answer != .alertSecondButtonReturn { signOut(deleting: answer == .alertThirdButtonReturn) }
    }

    func signOut(deleting: Bool) {
        quietly(["sign-out"] + (deleting ? ["--delete"] : [])) { [weak self] event in
            guard let self else { return }
            if event.event.string == "sharing" {
                self.noteSharing(event)
                self.say(deleting ? "You are signed out. What you have shared is deleted within a few minutes." : "You are signed out.")
            }
            if event.event.string == "error" {
                let alert = NSAlert()
                alert.messageText = "That did not work"
                alert.informativeText = (event.message.string ?? "").sentence
                alert.runModal()
            }
        }
    }
}

/// The window for that, on top of the main one.
struct SignInView: View {
    @EnvironmentObject private var model: AppModel
    @State private var step = SignIn.question           // stays while the window closes

    private var isFirst: Bool { model.sharesResults == nil }

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            switch step {
            case .question: question
            case .waiting: waiting
            case .code(let code, let page): typing(code, page)
            case .done(let account): done(account)
            case .problem(let reason): failed(reason)
            }
        }
        .padding(28)
        .frame(width: 520, alignment: .leading)
        .onAppear { if let now = model.signIn { step = now } }
        .onReceive(model.$signIn) { now in if let now { step = now } }
    }

    private func heading(_ said: String) -> some View {
        Text(said).font(.title.weight(.semibold)).accessibilityAddTraits(.isHeader)
            .fixedSize(horizontal: false, vertical: true)
    }

    private func words(_ said: String) -> some View {
        Text(said).fixedSize(horizontal: false, vertical: true)
    }

    private func note(_ said: String) -> some View {
        Text(said).font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
    }

    private func fact(_ symbol: String, _ said: String) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 10) {
            Image(systemName: symbol).foregroundColor(Ink.accent).frame(width: 20).accessibilityHidden(true)
            words(said)
        }
    }

    // MARK: the steps

    @ViewBuilder private var question: some View {
        HStack(spacing: 14) {
            Image(nsImage: NSApp.applicationIconImage).resizable().frame(width: 56, height: 56).accessibilityHidden(true)
            heading(isFirst ? "Welcome to Burnish" : "Sign in with GitHub")
        }
        words("Every drive burns a bit differently. Sign in with GitHub, and your first disc of a kind goes by what others with a drive "
              + "like yours have found. In return, Burnish shares how your discs turn out.")
        VStack(alignment: .leading, spacing: 11) {
            fact("checkmark.circle", "It shares your drive, the kind of disc, how it was burned, and how many errors it has.")
            fact("lock", "It never shares what you burn, the names of your files, or your drive’s serial number.")
            fact("person.crop.circle", "What it shares is public. For about a minute, GitHub shows your name next to it. After that, "
                 + "it’s in the database, which has no names.")
        }
        note("Without signing in, you can still burn, copy and test discs. Burnish then starts from nothing with every kind of disc. "
             + "You can change your mind at any time in the Burnish menu.")
        HStack(spacing: 10) {
            Spacer()
            Button(isFirst ? "Use Without Signing In" : "Cancel") {
                if isFirst { model.useWithoutSigningIn() } else { model.leaveSignIn() }
            }
            .keyboardShortcut(.cancelAction)
            Button("Sign In with GitHub") { model.beginSignIn() }.keyboardShortcut(.defaultAction)
        }
        .controlSize(.large)
    }

    @ViewBuilder private var waiting: some View {
        heading("Sign in with GitHub")
        HStack(spacing: 10) {
            ProgressView().controlSize(.small)
            words("Asking GitHub for a code")
            Spacer()
            Button("Cancel") { model.leaveSignIn() }.keyboardShortcut(.cancelAction).controlSize(.large)
        }
    }

    @ViewBuilder private func typing(_ code: String, _ page: URL) -> some View {
        heading("Type this code on GitHub")
        Text(code)
            .font(.system(size: 38, weight: .semibold, design: .monospaced))
            .textSelection(.enabled)
            .frame(maxWidth: .infinity)
            .padding(.vertical, 18)
            .background(Color.primary.opacity(0.06), in: RoundedRectangle(cornerRadius: 10))
        words("Burnish copies it for you. Paste it on the page that opens, then press Authorize.")
        note("GitHub says there that Burnish can act on your behalf. All it can do is write in its own project.")
        HStack(spacing: 10) {
            ProgressView().controlSize(.small)
            note("Waiting for GitHub")
            Spacer()
            Button("Cancel") { model.leaveSignIn() }.keyboardShortcut(.cancelAction)
            Button("Copy Code and Open GitHub") { model.copyAndOpen(code, page) }.keyboardShortcut(.defaultAction)
        }
        .controlSize(.large)
    }

    @ViewBuilder private func done(_ account: String) -> some View {
        heading("You’re signed in as \(account)")
        words("From now on, Burnish goes by what others have found, and shares every result of yours by itself, starting with the "
              + "ones that you have already. Thank you.")
        HStack {
            Spacer()
            Button("Done") { model.leaveSignIn() }.keyboardShortcut(.defaultAction).controlSize(.large)
        }
    }

    @ViewBuilder private func failed(_ reason: String) -> some View {
        heading("That didn’t work")
        words(reason)
        HStack(spacing: 10) {
            Spacer()
            Button(isFirst ? "Back" : "Close") { model.leaveSignIn() }.keyboardShortcut(.cancelAction)
            Button("Try Again") { model.beginSignIn() }.keyboardShortcut(.defaultAction)
        }
        .controlSize(.large)
    }
}
