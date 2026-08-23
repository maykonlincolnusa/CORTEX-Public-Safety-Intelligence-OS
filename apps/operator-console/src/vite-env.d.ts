/// <reference types="vite/client" />

declare module 'lucide-react' {
  import type { ComponentType, SVGProps } from 'react'
  interface IconProps extends SVGProps<SVGSVGElement> {
    size?: string | number
    strokeWidth?: string | number
    absoluteStrokeWidth?: boolean
  }
  export const Activity: ComponentType<IconProps>
  export const BellRing: ComponentType<IconProps>
  export const CircleDot: ComponentType<IconProps>
  export const Crosshair: ComponentType<IconProps>
  export const Eye: ComponentType<IconProps>
  export const KeyRound: ComponentType<IconProps>
  export const Layers3: ComponentType<IconProps>
  export const LogIn: ComponentType<IconProps>
  export const LogOut: ComponentType<IconProps>
  export const Map: ComponentType<IconProps>
  export const MoreHorizontal: ComponentType<IconProps>
  export const Pause: ComponentType<IconProps>
  export const Play: ComponentType<IconProps>
  export const RadioTower: ComponentType<IconProps>
  export const ScanLine: ComponentType<IconProps>
  export const Search: ComponentType<IconProps>
  export const Settings2: ComponentType<IconProps>
  export const ShieldCheck: ComponentType<IconProps>
  export const Target: ComponentType<IconProps>
  export const Waves: ComponentType<IconProps>
}
