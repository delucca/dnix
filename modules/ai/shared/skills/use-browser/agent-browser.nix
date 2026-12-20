{ stdenvNoCC, fetchurl }:

let
  assets = {
    aarch64-darwin = { name = "darwin-arm64"; hash = "sha256-vdZlzd78xhSI4P/jg9eu4z1Ht6a1s23HWuENHoJ4Jvc="; };
    aarch64-linux = { name = "linux-musl-arm64"; hash = "sha256-0hmUnPRIAcyRRv00aEmXDYWEWO7I9JvP5TxHX3w5L7M="; };
    x86_64-linux = { name = "linux-musl-x64"; hash = "sha256-L1RtZNz1+sqUuLmO/6eCM//iXeHXt4yDkqxETm6YWLM="; };
  };
  asset = assets.${stdenvNoCC.hostPlatform.system};
in
stdenvNoCC.mkDerivation (finalAttrs: {
  pname = "agent-browser";
  version = "0.45.0";

  src = fetchurl {
    url = "https://github.com/vercel-labs/agent-browser/releases/download/v${finalAttrs.version}/agent-browser-${asset.name}";
    inherit (asset) hash;
  };

  dontUnpack = true;
  dontStrip = true;

  installPhase = ''
    runHook preInstall
    install -Dm755 $src $out/bin/agent-browser
    runHook postInstall
  '';

  meta = {
    mainProgram = "agent-browser";
    platforms = builtins.attrNames assets;
  };
})
