# Atlas Core (Marketplace component 117187)

Source: marketplace-api.mendix.com per-version release notes, layer baseline. Versions newest first; 'min Mendix' is the lowest Studio Pro version the module version supports.

Module, Mendix, Platform, [marketplace](https://marketplace.mendix.com/link/component/117187)

| version | published | min Mendix |
|---|---|---|
| 4.8.0 | 2026-12-11 | 11.0.0 |
| 4.7.1 | 2026-11-20 | 11.0.0 |
| 4.7.0 | 2026-11-17 | 11.0.0 |
| 4.6.0 | 2026-10-27 | 11.0.0 |
| 4.5.1 | 2026-10-13 | 11.0.0 |
| 4.5.0 | 2026-09-16 | 11.0.0 |
| 4.4.0 | 2026-08-14 | 11.0.0 |
| 4.3.8 | 2026-08-06 | 11.0.0 |
| 4.3.7 | 2026-06-24 | 11.0.0 |
| 4.3.6 | 2026-04-28 | 11.0.0 |
| 4.3.5 | 2026-03-26 | 11.0.0 |
| 4.3.4 | 2026-02-26 | 11.0.0 |
| 4.3.3 | 2026-02-02 | 11.0.0 |
| 4.3.2 | 2026-01-21 | 11.0.0 |
| 4.3.0 | 2025-10-15 | 11.0.0 |
| 4.1.3 | 2025-07-28 | 11.0.0 |
| 4.1.2 | 2025-07-17 | 11.0.0 |
| 4.1.1 | 2025-07-02 | 11.0.0 |
| 4.1.0 | 2025-06-26 | 11.0.0 |
| 4.0.1 | 2025-06-02 | 11.0.0 |
| 4.0.0 | 2025-05-08 | 11.0.0 |
| 3.22.1 | 2026-11-20 | 10.24.0 |
| 3.22.0 | 2026-11-02 | 10.24.0 |
| 3.21.1 | 2026-10-13 | 10.24.0 |
| 3.21.0 | 2026-09-29 | 10.21.0 |
| 3.20.0 | 2026-01-21 | 10.21.0 |
| 3.19.0 | 2025-10-16 | 10.21.0 |
| 3.18.2 | 2025-08-07 | 10.21.0 |
| 3.18.1 | 2025-07-17 | 10.21.0 |
| 3.18.0 | 2025-05-27 | 10.21.0 |
| 3.17.0 | 2025-04-16 | 10.21.0 |
| 3.16.5 | 2025-06-02 | 10.12.6 |
| 3.16.4 | 2025-02-12 | 10.12.6 |
| 3.16.3 | 2025-01-30 | 10.12.6 |
| 3.16.2 | 2024-12-13 | 10.12.6 |
| 3.16.1 | 2024-12-09 | 10.12.6 |
| 3.15.0 | 2024-11-04 | 10.6.0 |
| 3.14.5 | 2024-10-02 | 10.6.0 |
| 3.14.4 | 2024-09-12 | 10.6.0 |
| 3.14.3 | 2024-07-31 | 10.6.0 |
| 3.14.2 | 2024-04-25 | 10.6.0 |
| 3.14.1 | 2024-04-04 | 10.6.0 |
| 3.14.0 | 2024-01-26 | 10.6.0 |
| 3.13.1 | 2024-01-17 | 10.6.0 |
| 3.13.0 | 2023-12-21 | 10.6.0 |
| 3.12.6 | 2026-01-28 | 9.24.0 |
| 3.12.5 | 2024-11-01 | 9.24.0 |
| 3.12.4 | 2024-10-02 | 9.24.0 |
| 3.12.3 | 2024-04-04 | 9.24.0 |
| … 37 older versions | | |

| version | type | change | affected | replaced by |
|---|---|---|---|---|
| 4.7.1 | fix | Fixed the top bar resizing and the page scrollbar flickering on Windows while typing in a text area (Dojo client, responsive top bar layout); apps that applied the overflow: hidden workaround in their theme can remove it. | top bar, overflow: hidden, Dojo client |  |
| 4.7.0 | fix | Wide logos are no longer squeezed: --brand-logo-height sets the height and the width follows. Apps that sized the logo in the open sidebar or top bar with --brand-logo-width must set the size on the logo image instead. | --brand-logo-height, --brand-logo-width, logo | --brand-logo-height |
| 4.7.0 | fix | The example neutral theme inverts the sidebar logo so the default logo tile stays visible; apps with their own logo remove that rule. | neutral theme, sidebar logo |  |
| 4.7.0 | fix | The login page template uses logo.svg; apps whose theme/web/login.html still points to logo.png can change it, or keep their own logo.png. | theme/web/login.html, logo.png, logo.svg | logo.svg |
| 4.7.0 | fix | The example neutral and dark themes used --font-color-base, which Atlas Core does not define. Apps with a theme copied from them replace var(--font-color-base) with var(--font-color-default). | --font-color-base, neutral theme, dark theme | --font-color-default |
| 4.7.0 | migration-step | The 'Previous look' block of 4.6 missed three lines. Apps that use it add --topbar-border-color and --navsidebar-border-color: var(--border-color-default), and --navsidebar-spacing: var(--spacing-medium). | Previous look, --topbar-border-color, --navsidebar-border-color, --navsidebar-spacing |  |
| 4.6.0 | breaking | The default theme is now Atlas Neutral. Everything an app did not set in theme/web/custom-variables.scss changes: brand colors, system font instead of Poppins, neutral page and border colors, smaller corners, soft labels, neutral default buttons, 32px logo. | Atlas Neutral, theme/web/custom-variables.scss, Poppins, brand colors |  |
| 4.6.0 | breaking | Navigation bars no longer follow --brand-primary: each layout has one primary bar (dark by default) and may have one secondary bar (light by default). | --brand-primary, navigation bars, Atlas_SideBar, Atlas_Default, Atlas_TopBar | --bar-primary-*, --bar-secondary-* |
| 4.6.0 | breaking | Atlas no longer sets the navigation region variables or the shared navigation colors; they still work as overrides, so a theme that sets them keeps its look. | --topbar-*, --sidebar-bg, --navsidebar-*, --navtopbar-*, --navbar-brand-name, --navigation-* |  |
| 4.6.0 | breaking | A theme that sets only a region's background must also set that region's text colors, or --navigation-color; otherwise the text is dark where that region is the secondary bar. | region background, --navigation-color |  |
| 4.6.0 | breaking | Layouts copied from Atlas get the bar colors only if they keep the region-topbar and region-sidebar classes; add the AppInfo snippet to show the app logo and name. | copied layouts, region-topbar, region-sidebar, AppInfo |  |
| 4.6.0 | breaking | Sidebar navigation items are full width, without rounded corners, and the icon box is 40px. | sidebar navigation |  |
| 4.6.0 | migration-step | To keep the previous look: before upgrading, paste the 'Previous look (Atlas Core 4.5)' block of the 4.6.0 release notes into the :root of theme/web/custom-variables.scss and delete every line for a variable the app already sets. Sidebar alignment and the current-page marker change regardless. | theme/web/custom-variables.scss, Previous look |  |
| 4.6.0 | feature | Added a default logo.svg (the Mendix brandmark) at the web root; the app's theme/web/logo.svg or a theme module's public/logo.svg overrides it. | logo.svg, theme/web/logo.svg |  |
| 4.6.0 | feature | Added a default chart palette for charts with theme configuration enabled; the app's theme/web/com.mendix.charts.json or a theme module's overrides it. | com.mendix.charts.json, charts |  |
| 4.6.0 | improvement | Layouts now show the logo and app name: Atlas_SideBar in the sidebar header, Atlas_Default and Atlas_TopBar in the top bar's .navbar-brand. | Atlas_SideBar, Atlas_Default, Atlas_TopBar, app name, logo |  |
| 4.6.0 | improvement | The Content.Mendix image is now the Mendix brandmark. | Content.Mendix |  |
| 4.6.0 | improvement | The language selector text follows the color of its bar; its 'Contrast' color setting is no longer used. | language selector, Contrast |  |
| 4.3.7 | breaking | Removed legacy styling for switch widget below version 3.0. | switch widget |  |
| 4.3.0 | breaking | Behavioral changes in layouts, particularly concerning topbar component. | layouts, topbar |  |
| 4.3.0 | breaking | Changed language selector to use combobox instead of language selector widget. | language selector | combobox |
| 4.1.0 | breaking | Design properties updates: introduced group names, form orientation on document level, label width on document level, properties on layout grid columns and rows. | design properties |  |
| 4.1.0 | breaking | Theme variables updates for accessibility, consistency and flexibility improvements. | theme variables |  |
| 4.0.0 | breaking | Atlas major changes. Atlas 4 fully utilizes CSS variables instead of SASS variables. |  |  |
| 3.22.1 | fix | Fixed the top bar resizing and the page scrollbar flickering on Windows while typing in a text area (Dojo client, responsive top bar layout); apps that applied the overflow: hidden workaround in their theme can remove it. | top bar, overflow: hidden, Dojo client |  |
| 3.22.0 | improvement | Renamed design properties to their Atlas Core 4 names; existing values are migrated automatically. Container: Align content to Align content (deprecated), Shade Light and Dark to 200 and 600. Text: Color Brand Secondary and White to Default and Contrast. | design properties, Align content, Shade, Color |  |
| 3.21.0 | improvement | The language selector retrieves the current user from the system user instead of the Administration module. | language selector, Administration module, System.User | System.User |
| 3.20.0 | breaking | Replaced Language selector widget with Combobox widget in layouts acting like language selector. | Language selector, Combobox | Combobox |
| 3.17.0 | requirement | Updated Studio Pro minimum version to 10.21 to support Mendix 11. |  |  |
| 3.16.3 | improvement | Changed import order of custom variable to make it work with CSS variables. | custom variable, CSS variables |  |
| 3.16.1 | requirement | Updated Atlas Core minimum version to Studio Pro 10.12.6. |  |  |
| 3.13.0 | migration-step | Updated feedback widget to Mendix Feedback Module; download or update Feedback Module from Marketplace. | Feedback Module | Mendix Feedback Module |
| 3.10.0 | requirement | Minimum required version of Studio Pro set to v9.24.0. |  |  |
| 3.9.0 | requirement | Minimal required version of Studio Pro is v9.18.4 and above. |  |  |
| 3.8.0 | improvement | Migrated from Google Fonts to locally hosted fonts. | fonts |  |
| 3.6.0 | requirement | Minimal required version of Studio Pro is v9.12.0 and above. |  |  |
| 3.5.0 | improvement | Updated Feedback widget to the latest version. | Feedback widget |  |
| 3.2.1 | fix | Fixed this module to be compatible with strict CSP mode. |  |  |
| 3.0.7 | improvement | Updated all widgets. |  |  |
| 3.0.5 | migration-step | Moved resource files from web/resources to public folder. | resource files |  |
| 3.0.4 | breaking | Removed restrictions to show toggle sidebar widget only on phones. | toggle sidebar widget |  |
| 3.0.4 | removal | Removed San Francisco font from default font variable. | default font variable |  |
| 3.0.3 | breaking | Changed default web responsive layout sidebar to be initially open. | Atlas_topbar responsive layout sidebar |  |
| 3.0.3 | breaking | Removed maxWidth property of dropdown widget to fix issue on large screens. | dropdown widget |  |
| 3.0.2 | improvement | Updated Feedback widget. | Feedback widget |  |
| 3.0.1 | breaking | Changed Scroll Container widget behaviour on Atlas_topbar to per region. | Scroll Container widget, Atlas_topbar |  |
| 3.0.1 | breaking | Renamed class name from .statuspage-subtite to .statuspage-subtitle. | .statuspage-subtite | .statuspage-subtitle |
