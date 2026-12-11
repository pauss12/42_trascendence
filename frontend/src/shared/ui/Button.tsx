import type { ComponentProps } from 'react'

interface ButtonProps extends ComponentProps<'button'> {
  tone?: 'primary' | 'secondary' | 'danger'
}

const tones = {
  primary:
    'bg-surface2 text-accent border-accent hover:bg-accent-hover hover:text-bg',
  secondary:
    'bg-surface text-text border-border hover:bg-surface2 hover:border-accent',
  danger:
    'bg-surface2 text-danger border-danger hover:bg-danger hover:text-white',
}

const buttonBase = {
  layout: 'px-4 py-2 rounded border',
  typography: 'font-bold',
  interaction: 'transition-colors duration-200 cursor-pointer',
  disabled:
    'disabled:opacity-50 disabled:cursor-not-allowed disabled:pointer-events-none',
}

const buttonBaseValues = Object.values(buttonBase).join(' ')

export const Button = ({
  tone = 'primary',
  type = 'button',
  className = '',
  children,
  ...props
}: ButtonProps) => {
  return (
    <button
      type={type}
      className={`${buttonBaseValues} ${tones[tone]} ${className}`}
      {...props}
    >
      {children}
    </button>
  )
}
