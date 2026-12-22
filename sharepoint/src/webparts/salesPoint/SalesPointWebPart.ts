import { Version } from '@microsoft/sp-core-library';
import { BaseClientSideWebPart } from '@microsoft/sp-webpart-base';

// Built from ../app by "npm run app". It carries its own copy of React.
import { mount } from '../../../vendor/salespoint-app';

export default class SalesPointWebPart extends BaseClientSideWebPart<{}> {
  private _unmount: (() => void) | undefined;

  public render(): void {
    // SharePoint calls render() again on resize and theme changes; the
    // dashboard keeps its own state, so it is mounted once.
    if (this._unmount) return;
    const host: HTMLElement = document.createElement('div');
    this.domElement.replaceChildren(host);
    this._unmount = mount(host);
  }

  protected onDispose(): void {
    this._unmount?.();
    this._unmount = undefined;
  }

  protected get dataVersion(): Version {
    return Version.parse('1.0');
  }
}
