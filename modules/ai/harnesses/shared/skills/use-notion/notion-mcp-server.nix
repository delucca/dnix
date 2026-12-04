{ stdenvNoCC, fetchurl, nodejs, makeWrapper }:

stdenvNoCC.mkDerivation (finalAttrs: {
  pname = "notion-mcp-server";
  version = "2.6.1";

  src = fetchurl {
    url = "https://registry.npmjs.org/@notionhq/notion-mcp-server/-/notion-mcp-server-${finalAttrs.version}.tgz";
    hash = "sha256-3aBR54Jx51S2xv5pB7+3HuKLPNge/o05+zkmjDsQrsU=";
  };

  nativeBuildInputs = [ makeWrapper ];

  # bin/cli.mjs is upstream's bundle: it carries its dependencies and reads the spec at ../scripts.
  installPhase = ''
    runHook preInstall
    install -Dm644 bin/cli.mjs $out/lib/notion-mcp-server/bin/cli.mjs
    install -Dm644 scripts/notion-openapi.json $out/lib/notion-mcp-server/scripts/notion-openapi.json
    makeWrapper ${nodejs}/bin/node $out/bin/notion-mcp-server \
      --add-flags $out/lib/notion-mcp-server/bin/cli.mjs \
      --set NODE_USE_ENV_PROXY 1
    runHook postInstall
  '';
})
