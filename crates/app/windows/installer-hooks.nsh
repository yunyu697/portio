; Portio 的 NSIS 安装后钩子：快捷方式图标按版本命名。
;
; Windows 按「快捷方式里写的图标路径 + 该文件时间」缓存图标。升级时 exe 还是同一个路径，
; 资源管理器可能继续显示上一版的旧图标，直到它自己愿意刷新为止。把 ico 复制到
; `%LOCALAPPDATA%\Portio\icons\portio-<版本>.ico`（即 `$INSTDIR\icons\`），再让快捷方式指向
; 这个新路径，缓存键就变了，不必重启资源管理器。
;
; 只更新已经存在的快捷方式：全新安装时快捷方式由完成页创建，用户在那一页取消勾选就不该
; 被安装器偷偷补一个。装在 `$INSTDIR` 里的图标会随卸载一起走，不额外留垃圾。

!macro NSIS_HOOK_POSTINSTALL
  ; 1. 把随包安装的 icon.ico 复制成本版专属文件名
  ${If} ${FileExists} "$INSTDIR\icons\icon.ico"
    CreateDirectory "$INSTDIR\icons"
    CopyFiles /SILENT "$INSTDIR\icons\icon.ico" "$INSTDIR\icons\portio-${VERSION}.ico"
  ${EndIf}

  ; 2. 已有桌面快捷方式：换成新图标；不存在就不新建
  ${If} ${FileExists} "$DESKTOP\${PRODUCTNAME}.lnk"
    CreateShortCut "$DESKTOP\${PRODUCTNAME}.lnk" "$INSTDIR\${MAINBINARYNAME}.exe" "" "$INSTDIR\icons\portio-${VERSION}.ico" 0
    !insertmacro SetLnkAppUserModelId "$DESKTOP\${PRODUCTNAME}.lnk"
  ${EndIf}

  ; 3. 开始菜单两种布局：带文件夹的与直接挂在 Programs 下的
  ${If} ${FileExists} "$SMPROGRAMS\$AppStartMenuFolder\${PRODUCTNAME}.lnk"
    CreateShortCut "$SMPROGRAMS\$AppStartMenuFolder\${PRODUCTNAME}.lnk" "$INSTDIR\${MAINBINARYNAME}.exe" "" "$INSTDIR\icons\portio-${VERSION}.ico" 0
    !insertmacro SetLnkAppUserModelId "$SMPROGRAMS\$AppStartMenuFolder\${PRODUCTNAME}.lnk"
  ${EndIf}
  ${If} ${FileExists} "$SMPROGRAMS\${PRODUCTNAME}.lnk"
    CreateShortCut "$SMPROGRAMS\${PRODUCTNAME}.lnk" "$INSTDIR\${MAINBINARYNAME}.exe" "" "$INSTDIR\icons\portio-${VERSION}.ico" 0
    !insertmacro SetLnkAppUserModelId "$SMPROGRAMS\${PRODUCTNAME}.lnk"
  ${EndIf}

  ; 旧版本 ico 不删：任务栏固定项可能还指着上一版的路径，删了会让那枚图标变空白。
  ; 每个版本只多 28 KB，留在安装目录里，卸载时随 icons 目录一起收掉。

  SetOutPath "$INSTDIR"
!macroend

!macro NSIS_HOOK_POSTUNINSTALL
  ; 本版图标在安装目录里；卸载时整目录一起收掉，别留一份孤儿 ico
  RMDir /r "$INSTDIR\icons"
!macroend
