# Least privilege: the app may only READ its own secret path.
path "secret/data/secureship/*" {
  capabilities = ["read"]
}
