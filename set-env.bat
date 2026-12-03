@echo off
set "AGY_ADC_AUTH=true"
set "CLOUDSDK_CORE_PROJECT=avital-8854"
set "GOOGLE_CLOUD_QUOTA_PROJECT=avital-8854"

setx AGY_ADC_AUTH "true"
setx CLOUDSDK_CORE_PROJECT "avital-8854"
setx GOOGLE_CLOUD_QUOTA_PROJECT "avital-8854"

echo Environment variables set permanently and for current session:
echo   AGY_ADC_AUTH=%AGY_ADC_AUTH%
echo   CLOUDSDK_CORE_PROJECT=%CLOUDSDK_CORE_PROJECT%
echo   GOOGLE_CLOUD_QUOTA_PROJECT=%GOOGLE_CLOUD_QUOTA_PROJECT%
