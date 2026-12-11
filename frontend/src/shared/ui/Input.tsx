import type { ComponentProps } from 'react'
import { useId } from 'react'

interface InputProps extends ComponentProps<'input'> {
  label: string
  error?: string
}

const inputBase = {
  layout: 'w-full px-3 py-1.5 rounded-md border',
  colors: 'bg-surface2 text-text placeholder:text-text-dim',
  interaction:
    'transition-colors duration-200 focus:outline-none focus:border-accent',
  disabled: 'disabled:opacity-50 disabled:cursor-not-allowed',
}

const inputBaseValues = Object.values(inputBase).join(' ')

export const Input = ({
  label,
  error,
  type = 'text',
  className = '',
  ...props
}: InputProps) => {
  const inputId = useId()
  const borderColor = error ? 'border-danger' : 'border-border'

  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={inputId} className="text-sm font-bold text-accent">
        {label}
      </label>
      <input
        id={inputId}
        type={type}
        className={`${inputBaseValues} ${borderColor} ${className}`}
        {...props}
      />
      {error && <span className="text-sm text-danger">{error}</span>}
    </div>
  )
}
