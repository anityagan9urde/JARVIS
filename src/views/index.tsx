import type { View } from '../commands'
import type { Jarvis } from '../useJarvis'
import { Activity, Missions } from './Missions'
import { Observe } from './Observe'
import { Stats } from './Stats'
import { Goals, Tasks, Today } from './Tasks'
import { Weather } from './Weather'
import { Feeds } from './Feeds'
import { Health } from './Health'
import { Music } from './Music'
import { Room } from './Room'
import { Watching } from './Watching'

/** The words the owner sees for each view. */
export const VIEW_NAMES: Record<View, string> = {
  today: 'Today',
  tasks: 'Tasks',
  goals: 'Goals',
  missions: 'Missions',
  weather: 'Air',
  feeds: 'Cameras',
  watching: 'Watching',
  room: 'Room',
  music: 'Music',
  health: 'Health',
  activity: 'Activity',
  stats: 'This computer',
  observe: 'Show me',
}

export function ViewContent({ view, jarvis }: { view: View; jarvis: Jarvis }) {
  switch (view) {
    case 'today': return <Today jarvis={jarvis} />
    case 'tasks': return <Tasks jarvis={jarvis} />
    case 'goals': return <Goals jarvis={jarvis} />
    case 'missions': return <Missions jarvis={jarvis} />
    case 'weather': return <Weather jarvis={jarvis} />
    case 'feeds': return <Feeds />
    case 'watching': return <Watching />
    case 'room': return <Room />
    case 'music': return <Music />
    case 'health': return <Health />
    case 'activity': return <Activity jarvis={jarvis} />
    case 'stats': return <Stats jarvis={jarvis} />
    case 'observe': return <Observe />
  }
}
