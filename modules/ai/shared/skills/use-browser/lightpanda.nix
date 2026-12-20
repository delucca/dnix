{ lib, stdenv, fetchurl, autoPatchelfHook, makeWrapper, runtimeShell }:

let
  assets = {
    aarch64-darwin = { name = "aarch64-macos"; hash = "sha256-GieoaSvA44IfvL1RCGCO9SM9LWQJf/DPeDfRvp/j8Ds="; };
    aarch64-linux = { name = "aarch64-linux"; hash = "sha256-JuAEKlL0k9jMGwT670KuqbRr75zPzIYXAJi9MwwZqJA="; };
    x86_64-linux = { name = "x86_64-linux"; hash = "sha256-qb/0wLhJhDPNFtgWWl5bRxgeVpDUyOHwEdYB8fLopGc="; };
  };
  asset = assets.${stdenv.hostPlatform.system};
in
stdenv.mkDerivation (finalAttrs: {
  pname = "lightpanda";
  version = "1.0.6";

  src = fetchurl {
    url = "https://github.com/lightpanda-io/browser/releases/download/${finalAttrs.version}/lightpanda-${asset.name}";
    inherit (asset) hash;
  };

  nativeBuildInputs = [ makeWrapper ] ++ lib.optional stdenv.hostPlatform.isLinux autoPatchelfHook;

  dontUnpack = true;
  dontStrip = true;

  # agent-browser refuses --args with Lightpanda, so the flags it lacks go in a second command.
  # Lightpanda ignores the proxy variables, and a sandbox lets only its proxy out.
  installPhase = ''
    runHook preInstall
    install -Dm755 $src $out/libexec/lightpanda
    makeWrapper $out/libexec/lightpanda $out/bin/lightpanda \
      --set LIGHTPANDA_DISABLE_TELEMETRY true
    cat > $out/bin/use-browser-lightpanda <<EOF
    #!${runtimeShell}
    proxy=\''${HTTPS_PROXY:-\''${https_proxy:-\''${HTTP_PROXY:-\''${http_proxy:-}}}}
    exec $out/bin/lightpanda "\$@" --load-resources iframe --load-resources stylesheet \''${proxy:+--http-proxy "\$proxy"}
    EOF
    chmod +x $out/bin/use-browser-lightpanda
    runHook postInstall
  '';

  meta = {
    mainProgram = "lightpanda";
    platforms = builtins.attrNames assets;
  };
})
