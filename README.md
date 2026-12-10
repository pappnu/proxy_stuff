# Proxy stuff

A plugin for additional [Proxyshop](https://github.com/Investigamer/Proxyshop) templates.

## Templates

- **Borderless Showcase**  
   _Please note that this template has a lower than normal bottom area reserved for the collector info fields._
- **Borderless Enhanced**
- **Vectorized Borderless Planeswalker**
- **Normal Unified**  
  Incomplete mostly vector based "normal" style template based on an upscaled Adventure template from main Proxyshop combined with a mishmash of assets from various sources. Does not support colorless non-artifact cards, though those cards usually have tall art which one might as well use to make a fancier borderless render.

## Requirements

- The latest version of my unofficial [development build of Proxyshop](https://github.com/pappnu/Proxyshop/releases). I have submitted the required changes to be merged to the official Proxyshop, but as long as the original maintainer won't proceed with the review process the official version will remain incompatible. It's also not advisable to keep waiting for the merge to the official version as some of my PRs have been waiting for feedback for over a year as of 2026-05-21.
- Photoshop 23.5 or newer

## Installation

### Using Proxyshop's plugin manager (recommended)

1. Open Proxyshop.
2. Open the [plugin manager](https://github.com/pappnu/Proxyshop#plugins) by pressing the _Plugins_ button. (If you can't find the button you likely have an outdated version of Proxyshop. See [requirements](#requirements))
3. Press _Download_ next to the _Proxy Stuff_ entry.
4. After the plugin download completes download the templates via Proxyshop's [updater](https://github.com/pappnu/Proxyshop#updater) (recommended) or manually from [here](https://drive.google.com/drive/folders/1Q4JgzLOWCocjh56MKTfHgSPGMS-QQtOL). Manually downloaded templates (.psd files) should be placed at `/path/to/your/Proxyshop/plugins/proxy_stuff/templates` directory. Please note that Proxyshop's template updater can't determine the version of manually downloaded templates and will likely offer updates for them even if they are actually up-to-date.
5. Look at the [Troubleshooting](#troubleshooting) section as it is quite likely that you will encounter at least the [Confirmation dialog halts the rendering](#confirmation-dialog-halts-the-rendering) problem.

### Manually

1. Download the latest [release](https://github.com/pappnu/proxy_stuff/releases) and extract the archive to your plugins folder (`/path/to/your/Proxyshop/plugins/`). You should end up with the following file structure:
   ```
   Proxyshop
   ├── plugins
   │   └── proxy_stuff
   │       ├── manifest.yml
   │       └── ...
   ├── Proxyshop.exe
   └── ...
   ```
2. Download the templates via Proxyshop's [updater](https://github.com/pappnu/Proxyshop#updater) (recommended) or manually from [here](https://drive.google.com/drive/folders/1Q4JgzLOWCocjh56MKTfHgSPGMS-QQtOL). Manually downloaded templates (.psd files) should be placed at `/path/to/your/Proxyshop/plugins/proxy_stuff/templates` directory. Please note that Proxyshop's template updater can't determine the version of manually downloaded templates and will likely offer updates for them even if they are actually up-to-date.
3. Look at the [Troubleshooting](#troubleshooting) section as it is quite likely that you will encounter at least the [Confirmation dialog halts the rendering](#confirmation-dialog-halts-the-rendering) problem.

## Troubleshooting

### The plugin won't load

Ensure that you have the latest Proxyshop build (see [Requirements](#requirements)) and that your installation follows the aforementioned file structure (see [Installation](#installation)).

### Confirmation dialog halts the rendering

If you get a confirmation dialog that says "This opeartion will turn a live shape into a regular path. Continue?", tick the "Don't show again" checkbox and press "Yes". Then try rendering the card again. The dialog likely follows the language of your Photoshop installation, so you might not see the exact same message as mentioned here.

### File not found error is raised

If you get an error similar to `FileNotFoundError: [Errno 2] No such file or directory: 'path\to\proxy_stuff\dist\<some_name>.js'`, you should use a [prebuilt release](https://github.com/pappnu/proxy_stuff/releases) or transpile the TypeScript scripts yourself as described in the [Development environment](#development-environment) section.

### None of the above help

You could open an issue. Make sure to attach the log, if one exists, from Proxyshop to your issue.

## Development environment

Node.js is required in addition to the basic requirements.

Install dependencies

```
npm install
```

Transpile scripts

```
npm run build
```

## Credits

Thanks to all to those that have helped in various ways with the development of this plugin:

- Kapa the Bard, creator of Polymath Proxy
- [Alex Taxiera](https://github.com/alex-taxiera)

This plugin uses assets from existing Proxyshop templates, so look at [Proxyshop's credits](https://github.com/Investigamer/Proxyshop#-credits) too see whose work those are.

## Licence

MIT
