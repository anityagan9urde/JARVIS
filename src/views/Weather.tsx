import { useEffect, useState, type FormEvent } from 'react'

import { api } from '../api'
import { clockLabel } from '../format'
import type { WeatherReport, WeatherSettings } from '../types'
import { weatherReport } from '../session'
import type { Jarvis } from '../useJarvis'
import { Trend } from './Stats'
import AirMap from './AirMap'

const CONTROLLERS: Record<string, string> = {
  model: 'CAMS model', government: 'Government stations', citizen: 'Citizen sensors', own: 'Your sensor',
}
const SOURCE_NAMES: Record<string, string> = {
  cams: 'Copernicus CAMS model', waqi: 'WAQI government stations', openaq: 'OpenAQ stations',
  sensor_community: 'Sensor.Community citizens', airgradient: 'AirGradient citizens', own: 'Your own sensor',
}
const SKY: Record<number, string> = {
  0: 'clear', 1: 'mostly clear', 2: 'partly cloudy', 3: 'overcast', 45: 'fog', 48: 'fog', 51: 'light drizzle', 53: 'drizzle', 55: 'heavy drizzle',
  61: 'light rain', 63: 'rain', 65: 'heavy rain', 80: 'showers', 81: 'showers', 82: 'heavy showers', 95: 'thunderstorm', 96: 'thunderstorm', 99: 'thunderstorm',
}

function agreementWords(report: WeatherReport): string {
  const air = report.air
  if (air.agreement === 'none') return 'No air source could be reached.'
  if (air.agreement === 'single') {
    const only = air.groups[0]?.controller
    return 'From one source only: ' + (CONTROLLERS[only] ?? only ?? 'unknown') + '. Add a WAQI token below to compare it with the government stations.'
  }
  const [low, high] = air.spread ?? [0, 0]
  return (air.agreement === 'agree' ? 'The sources agree' : 'The sources disagree') + ', reading between ' + low + ' and ' + high + '.'
}

function sourceStatus(name: string, status: { status: string; count?: number; detail?: string }): string {
  if (status.status === 'ok') {
    if (name === 'sensor_community' || name === 'airgradient') return status.count ? status.count + ' nearby' : 'none within 15 km'
    return status.count ? 'reporting' : 'no recent reading'
  }
  if (status.status === 'no key') return 'needs a free key'
  if (status.status === 'not set') return 'not set up'
  return 'unreachable'
}

function Settings({ onSaved }: { onSaved: () => void }) {
  const [settings, setSettings] = useState<WeatherSettings | null>(null)
  const [saved, setSaved] = useState('')
  const [problem, setProblem] = useState('')

  useEffect(() => { void api.weatherSettings().then(setSettings).catch(() => undefined) }, [])
  if (!settings) return null

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const keys: Record<string, string> = {}
    for (const name of ['waqi', 'openaq']) {
      const value = String(form.get(name) || '').trim()
      if (value) keys[name] = value
      if (form.get('forget-' + name) === 'on') keys[name] = ''
    }
    try {
      const next = await api.saveWeatherSettings({
        name: String(form.get('name') || '').trim(),
        lat: Number(form.get('lat')),
        lon: Number(form.get('lon')),
        own_sensor: String(form.get('own_sensor') || '').trim(),
        keys,
      })
      setSettings(next)
      setProblem('')
      setSaved('Saved. Checking the sources again.')
      onSaved()
    } catch (cause) {
      setProblem(cause instanceof Error ? cause.message : 'The settings were not saved.')
    }
  }

  return (
    <form className="editor" onSubmit={save} key={JSON.stringify(settings)}>
      <div className="editor-pair">
        <label>Place<input name="name" defaultValue={settings.name} maxLength={80} /></label>
        <label>Latitude<input name="lat" type="number" step="0.01" defaultValue={settings.lat} /></label>
        <label>Longitude<input name="lon" type="number" step="0.01" defaultValue={settings.lon} /></label>
      </div>
      <p className="view-note">Services only ever receive these coordinates rounded to about 10 km.</p>
      <div className="editor-pair">
        <label>WAQI token{settings.keys.waqi ? ' (saved)' : ''}<input name="waqi" type="password" autoComplete="off" placeholder={settings.keys.waqi ? 'Leave empty to keep it' : 'Free from aqicn.org/data-platform/token'} /></label>
        <label>OpenAQ key{settings.keys.openaq ? ' (saved)' : ''}<input name="openaq" type="password" autoComplete="off" placeholder={settings.keys.openaq ? 'Leave empty to keep it' : 'Free from explore.openaq.org'} /></label>
      </div>
      {(settings.keys.waqi || settings.keys.openaq) && (
        <div className="editor-pair">
          {settings.keys.waqi && <label className="check"><input type="checkbox" name="forget-waqi" /> Forget the WAQI token</label>}
          {settings.keys.openaq && <label className="check"><input type="checkbox" name="forget-openaq" /> Forget the OpenAQ key</label>}
        </div>
      )}
      <label>Your own sensor's address on the home network<input name="own_sensor" defaultValue={settings.own_sensor} placeholder="An AirGradient monitor, for example 192.168.1.50" /></label>
      <div className="editor-actions"><button type="submit">Save</button></div>
      {saved && <p className="view-note">{saved}</p>}
      {problem && <p className="problem" role="alert">{problem}</p>}
    </form>
  )
}

export function Weather({ jarvis }: { jarvis: Jarvis }) {
  const [report, setReport] = useState<WeatherReport | null>(null)
  const [home, setHome] = useState<{ lat: number; lon: number } | null>(null)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const [editing, setEditing] = useState(false)

  async function load(refresh: boolean) {
    setBusy(true)
    try {
      const next = refresh ? await api.refreshWeather() : await api.weather()
      setReport(next)
      weatherReport.set(next)
      setProblem('')
      if (!refresh && next.at === null) void load(true)
    } catch (cause) {
      setProblem(cause instanceof Error ? cause.message : 'The weather is unavailable.')
    } finally {
      setBusy(false)
    }
  }

  useEffect(() => {
    void load(false)
    void api.weatherSettings().then((value) => setHome({ lat: value.lat, lon: value.lon })).catch(() => undefined)
    const timer = window.setInterval(() => { void load(false) }, 5 * 60 * 1000)
    return () => window.clearInterval(timer)
  }, [])

  const air = report?.air
  const now = report?.weather?.now
  const hours = report?.weather?.hours ?? []
  const wettest = hours.reduce<typeof hours[number] | null>((best, hour) => (!best || hour.rain_chance > best.rain_chance ? hour : best), null)
  const age = report?.age_minutes

  return (
    <div className="view weather">
      <h2>Air and weather</h2>
      <p className="view-note">
        {report?.place ?? 'Home'}.{' '}
        {age === null || age === undefined ? '' : age < 2 ? 'Checked just now.' : 'Checked ' + age + ' minutes ago.'}
        {report?.air_is_old ? ' The sources could not be reached, so this is the last good reading.' : ''}{' '}
        <button className="plain-action" disabled={busy} onClick={() => void load(true)}>{busy ? 'Checking' : 'Check now'}</button>
      </p>

      {air && air.pm25 !== null ? (
        <div className={'air-headline band-' + (air.band ?? '').replace(' ', '-')}>
          <p className="air-number">{air.india_aqi}</p>
          <div>
            <p className="air-band">{air.band}</p>
            <p className="air-detail">India AQI. PM2.5 {air.pm25} µg/m³, US AQI {air.us_aqi}.</p>
          </div>
        </div>
      ) : <p className="empty">{busy ? 'Checking the sources.' : 'No air reading yet.'}</p>}
      {report && <p className="air-agreement">{agreementWords(report)}</p>}
      {air && air.flags.length > 0 && <ul className="air-flags">{air.flags.map((flag, index) => <li key={index}>{flag.detail}</li>)}</ul>}

      {now && (
        <p className="weather-now">
          {Math.round(now.temperature)}°C, feels like {Math.round(now.feels_like)}°C, {SKY[now.code] ?? 'sky unknown'}.
          Humidity {now.humidity}%, wind {Math.round(now.wind)} km/h, visibility {Math.round(now.visibility_m / 1000)} km.
          {wettest && wettest.rain_chance >= 30 ? ' Rain most likely around ' + clockLabel(wettest.at).slice(0, 5) + ', ' + wettest.rain_chance + '% chance.' : ' Little chance of rain today.'}
        </p>
      )}
      {hours.length > 1 && (
        <dl className="readings">
          <div><dt>Temperature, next 24 hours</dt><dd>{Math.round(Math.min(...hours.map((hour) => hour.temperature)))} to {Math.round(Math.max(...hours.map((hour) => hour.temperature)))}°C</dd><Trend points={hours.map((hour) => hour.temperature)} max={Math.max(...hours.map((hour) => hour.temperature)) + 2} /></div>
          <div><dt>PM2.5 forecast</dt><dd>{Math.round(Math.min(...hours.map((hour) => hour.pm25 ?? 0)))} to {Math.round(Math.max(...hours.map((hour) => hour.pm25 ?? 0)))} µg/m³</dd><Trend points={hours.map((hour) => hour.pm25 ?? 0)} max={Math.max(60, ...hours.map((hour) => hour.pm25 ?? 0))} /></div>
          <div><dt>Rain chance</dt><dd>{Math.max(...hours.map((hour) => hour.rain_chance)) ? 'up to ' + Math.max(...hours.map((hour) => hour.rain_chance)) + '%' : 'none expected'}</dd><Trend points={hours.map((hour) => hour.rain_chance)} max={100} /></div>
        </dl>
      )}

      <AirMap home={home} />

      {report && Object.keys(report.sources).length > 0 && (
        <>
          <h3>Sources</h3>
          <ul className="rows plain air-sources">
            {Object.entries(report.sources).filter(([name]) => name !== 'forecast').map(([name, status]) => {
              const readings = air?.groups.flatMap((group) => group.sources.filter((source) => source.source === name || source.source.startsWith(name.replace('_', '-') + ':') || source.source.startsWith(name + ':'))) ?? []
              return (
                <li key={name} className={'row' + (status.status === 'failed' ? ' failed' : '')}>
                  <div className="row-body">
                    <span className="row-title static">{SOURCE_NAMES[name] ?? name}</span>
                    <p className="row-meta">
                      <span>{sourceStatus(name, status)}</span>
                      {readings.map((reading) => <span key={reading.source}>{reading.label} {reading.pm25}{reading.distance_km ? ', ' + reading.distance_km + ' km away' : ''}</span>)}
                      {status.status === 'failed' && status.detail && <span>{status.detail}</span>}
                    </p>
                  </div>
                </li>
              )
            })}
          </ul>
        </>
      )}

      {report && report.alerts.length > 0 && (
        <>
          <h3>Today's alerts</h3>
          <ul className="rows plain">{report.alerts.map((alert) => <li key={alert.id} className="row"><div className="row-body"><span className="row-title static">{alert.text}</span><p className="row-meta"><span>{clockLabel(alert.created_at).slice(0, 5)}</span></p></div></li>)}</ul>
        </>
      )}

      <h3>Place, keys and your own sensor</h3>
      {editing ? <Settings onSaved={() => void load(true)} /> : <p><button className="plain-action" onClick={() => setEditing(true)}>Change the place, add keys, or connect a sensor</button></p>}
      {problem && <p className="problem" role="alert">{problem}</p>}
      {jarvis.error && null}
    </div>
  )
}
