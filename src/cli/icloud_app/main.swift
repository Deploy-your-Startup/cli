import Foundation
import LocalAuthentication
import Security

// The executable is the entitlement boundary. Require user presence even
// when another local process invokes it directly.
let args = CommandLine.arguments
guard args.count == 3, ["read", "write"].contains(args[1]),
      args[2].range(of: #"^VAULT_PASSWORD_[A-Z0-9_]+$"#, options: .regularExpression) != nil,
      isatty(STDOUT_FILENO) == 0 else { exit(2) }

let action = args[1]
let service = args[2]
let query: [String: Any] = [
    kSecClass as String: kSecClassGenericPassword,
    kSecAttrService as String: service,
    kSecAttrAccount as String: "startup",
    kSecUseDataProtectionKeychain as String: true,
    kSecAttrSynchronizable as String: true,
]

func performRequest() -> Int32 {
    if action == "read" {
        var request = query
        request[kSecReturnData as String] = true
        var item: CFTypeRef?
        let status = SecItemCopyMatching(request as CFDictionary, &item)
        if status == errSecItemNotFound { return 44 }
        guard status == errSecSuccess, let data = item as? Data, !data.isEmpty else { return 1 }
        FileHandle.standardOutput.write(data)
        return 0
    }

    let data = FileHandle.standardInput.readDataToEndOfFile()
    guard !data.isEmpty else { return 1 }
    var item = query
    item[kSecValueData as String] = data
    item[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlocked
    let status = SecItemAdd(item as CFDictionary, nil)
    if status == errSecDuplicateItem {
        let changes = [kSecValueData as String: data]
        return SecItemUpdate(query as CFDictionary, changes as CFDictionary) == errSecSuccess ? 0 : 1
    }
    return status == errSecSuccess ? 0 : 1
}

let context = LAContext()
let verb = action == "read" ? "release to the requesting process" : "save or replace"
context.evaluatePolicy(.deviceOwnerAuthentication,
    localizedReason: "Allow StartupVault to \(verb) the iCloud Keychain entry \(service)") { ok, _ in
    guard ok else { exit(1) }
    exit(performRequest())
}
dispatchMain()
