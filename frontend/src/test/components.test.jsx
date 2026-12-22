import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { validateFile } from '../components/logs/UploadDropzone'
import { ChipToggleGroup, ScoreBar, SeverityBadge } from '../components/ui'

describe('SeverityBadge', () => {
  it('always shows the level as text (not colour alone)', () => {
    render(<SeverityBadge level="CRITICAL" />)
    expect(screen.getByText('CRITICAL')).toBeInTheDocument()
  })
})

describe('ScoreBar', () => {
  it('labels the score as uncalibrated', () => {
    render(<ScoreBar score={0.6123} />)
    expect(screen.getByText('0.612')).toBeInTheDocument()
    expect(screen.getByTitle(/not a probability/i)).toBeInTheDocument()
  })
})

describe('ChipToggleGroup', () => {
  it('toggles values on and off', () => {
    const onChange = vi.fn()
    const opts = [{ value: 'ERROR', label: 'ERROR' }, { value: 'INFO', label: 'INFO' }]
    const { rerender } = render(<ChipToggleGroup options={opts} selected={[]} onChange={onChange} />)
    fireEvent.click(screen.getByText('ERROR'))
    expect(onChange).toHaveBeenLastCalledWith(['ERROR'])
    rerender(<ChipToggleGroup options={opts} selected={['ERROR']} onChange={onChange} />)
    expect(screen.getByText('ERROR')).toHaveAttribute('aria-pressed', 'true')
    fireEvent.click(screen.getByText('ERROR'))
    expect(onChange).toHaveBeenLastCalledWith([])
  })
})

describe('validateFile', () => {
  const file = (name, size) => ({ name, size })
  it('accepts supported files', () => {
    expect(validateFile(file('app.LOG', 10))).toBeNull()
  })
  it('rejects bad extensions, empty and oversized files', () => {
    expect(validateFile(file('a.exe', 10))).toMatch(/Unsupported/)
    expect(validateFile(file('noext', 10))).toMatch(/Unsupported/)
    expect(validateFile(file('a.log', 0))).toMatch(/empty/)
    expect(validateFile(file('a.log', 60 * 1024 * 1024), { maxMb: 50 })).toMatch(/limit is 50 MB/)
  })
})
