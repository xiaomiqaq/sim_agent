import asyncio
import aiohttp
import json

import os
import subprocess
import threading

import sys
sys.path.append('../../script')
try:
    print("try import IFGis")
    import IFGis
except Exception as e:
    print(f"异常: {e}")
    

async def func1(url,params):
    async with aiohttp.ClientSession() as session:
        async with session.get(url,params=params) as r:
            print(r.url)
            print(await r.text())

def callFunc(strPara):
    jsonPara = json.load(open(strPara, encoding="utf-8"))
    objectList = dict(jsonPara)
    taskobj=dict(objectList)["para"]
    tasks =[]
    for task in taskobj:
        tasks.append(func1(dict(task)["strAddress"],{"cmdLine":dict(task)["cmdLine"]}))
    event_loop = asyncio.get_event_loop()
    results = event_loop.run_until_complete(asyncio.gather(*tasks))
    event_loop.close()
    


if __name__ == '__main__':
    print("自动启动服务程序...")
    
    # 设置程序 path 环境变量
    os.environ["path"] = r"D:\Qt\Qt5.12.12\5.12.12\msvc2015_64\bin;E:\hg\hgt-prj\InstallLibs\3rdpartyX64_VS15\bin;D:\ProgramData\Anaconda3;"+os.environ["path"]
    
    strExePath_DeliveryPlanning = "E:/hg/Project/cwds/bin/Debug/DeliverPlanningService.exe"
    processPlanningServer = subprocess.Popen([strExePath_DeliveryPlanning], stdin=subprocess.PIPE)

    strExePath_PathPlan = "E:/hg/Project/cwds/bin/Debug/PathPlan.exe"
    processPathPlanServer = subprocess.Popen([strExePath_PathPlan], stdin=subprocess.PIPE)
    
    strExePath_loadJ16Kneeboardpy = ["python", "E:/hg/hgt-prj/AppData070/script/loadJ16kneeboard_server.py"]
    processLoadJ16Kneeboard = subprocess.Popen(strExePath_loadJ16Kneeboardpy, stdin = subprocess.PIPE, stdout = subprocess.PIPE)
    print(processLoadJ16Kneeboard)
    
    strPyPath_loadcsvFileServer = ["python", "E:/hg/hgt-prj/AppData070/script/loadcsvFileServer.py"]
    processLoadCSVFile= subprocess.Popen(strPyPath_loadcsvFileServer, stdin = subprocess.PIPE, stdout = subprocess.PIPE)
    print(processLoadCSVFile)
    
    strExePath_convert_csv_datas = "E:/hg/Project/cwds/bin/Debug/convert_csv_datas.exe"
    processPathPlanServer = subprocess.Popen([strExePath_convert_csv_datas], stdin=subprocess.PIPE)
    
    # strExePath_UiDeliverPlanning = "E:/hg/Project/cwds/bin/Debug/UiDeliverPlanning.exe"
    # processPlanningUIServer = subprocess.Popen([strExePath_UiDeliverPlanning], stdin=subprocess.PIPE)
    
    # strJson = "aiopara.json"
    # callFunc(strJson)
    