const { build } = require("../package.json");

module.exports = {
  files: build.files,
  appId: "io.github.apelsito.freehand",
  extraMetadata: {
    author: "apelsito",
    description: "Freehand Desktop for Windows (preview)",
    homepage: "https://github.com/apelsito/FreeHand",
  },
  extraResources: [
    ...build.extraResources,
    { from: "runtime/git", to: "git" },
    { from: "../LICENSE", to: "licenses/Freehand.txt" },
    { from: "../THIRD_PARTY_NOTICES.md", to: "licenses/Freehand-third-party.md" },
    { from: "scripts/windows-third-party-notices.txt", to: "licenses/Windows-third-party.txt" },
  ],
  win: {
    target: [{ target: "nsis", arch: ["x64"] }],
    icon: "build/icon.png",
    artifactName: "Freehand-${version}-windows-${arch}-setup.${ext}",
  },
  nsis: {
    oneClick: true,
    perMachine: false,
    createDesktopShortcut: false,
    differentialPackage: false,
  },
  publish: null,
};
