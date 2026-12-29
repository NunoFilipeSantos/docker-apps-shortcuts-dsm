// The settings window: a normal DSM window around the settings page.
// The page takes DSM's session token from its parent window (see token() in settings.html).
Ext.define("SYNO.SDS.DockerApps.Settings", {
  extend: "SYNO.SDS.AppInstance",
  appWindowName: "SYNO.SDS.DockerApps.MainWindow",
});

Ext.define("SYNO.SDS.DockerApps.MainWindow", {
  extend: "SYNO.SDS.AppWindow",
  constructor: function (config) {
    this.appInstance = config.appInstance; // DSM reads the title and icon from it while building the window
    this.callParent([Ext.apply({
      width: 760, height: 640, minWidth: 480, minHeight: 360,
      layout: "fit", showHelp: false,
      items: [{
        xtype: "box",
        autoEl: {
          tag: "iframe", src: "/webman/3rdparty/DockerApps/index.cgi", title: "Docker Apps Shortcuts",
          frameborder: "0", style: "width:100%;height:100%;border:0",
        },
      }],
    }, config)]);
  },
});
