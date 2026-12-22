# SalesPoint web part (SharePoint pilot)

Hosts the dashboard in SharePoint as an SPFx 1.24 web part. The pilot was approved
by the Product Owner on Dec 22, 2026: SharePoint only, no Azure.

**This version (step 1) shows sample data only.** It reads and saves nothing in
SharePoint, asks for no permissions, and has PreBook switched off.

## How it is built

`../app` is bundled into one script (`npm run app` writes `vendor/salespoint-app.js`),
and the web part calls its `mount()`. The dashboard renders in a shadow root, so
SharePoint's styles and ours stay apart. Page addresses go after a `#`.

What differs from the Mac version is set in `../app/src/sharepoint.tsx`. Data access
goes through `../app/src/lib/dataSource.ts`; SharePoint libraries (step 2 and 3) and
any later Azure version are new implementations of that interface.

## Build and test

Node 22. Once: `npm ci` here and in `../app`.

```bash
npm run build    # -> sharepoint/solution/salespoint-dashboard.sppkg
npm test         # walks every screen in a stand-in SharePoint page (needs Playwright)
```

`node test/webpart.test.mjs --compare http://127.0.0.1:5200` also compares each screen's
text with the Mac version. Start that one on sample data: `SALESPOINT_DATA_DIR=/none npm run dev`.

## Put it on a test site

1. Give the test site its own app catalog, so the app can't reach other sites. This
   needs PowerShell or the Microsoft 365 CLI, and site admin rights on both the
   company's main app catalog and the test site:
   `m365 spo site appcatalog add --siteUrl https://<tenant>.sharepoint.com/sites/<test site>`
   ([requirements](https://learn.microsoft.com/sharepoint/dev/general-development/site-collection-app-catalog))
2. In that site's **Apps for SharePoint** library, upload the `.sppkg` and confirm the prompt.
3. On the site: **Settings > Add an app**, and add **salespoint-dashboard**.
4. Create a page and add the **SalesPoint dashboard** web part in a full-width section.
   If the New > Page screen offers app pages, that layout gives it the whole window.

For a new release, raise the version in `config/package-solution.json` and
`package.json`, then upload the new package over the old one.
