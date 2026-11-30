import { Entity, PrimaryGeneratedColumn, Column, CreateDateColumn, UpdateDateColumn } from 'typeorm';

export interface Participant { hospitalId: string; name: string; clientId: number }
export interface SubmittedUpdate { round: number; baseModelHash: string; numSamples: number; delta: number[]; digest: string }
export interface LocalEvaluation { testCount: number; confusionMatrix: number[][] }

@Entity('federation_sessions')
export class FederationSession {
  @PrimaryGeneratedColumn('uuid') id: string;
  @Column({ length: 160 }) name: string;
  @Column('uuid') createdBy: string;
  @Column({ default: 'training' }) status: string;
  @Column('int', { default: 1 }) currentRound: number;
  @Column('int') numRounds: number;
  @Column('jsonb') config: Record<string, any>;
  @Column('jsonb') participants: Participant[];
  @Column('jsonb', { select: false }) secretHashes: Record<string, string>;
  @Column('jsonb') parameters: number[];
  @Column('jsonb', { default: {} }) updates: Record<string, SubmittedUpdate>;
  @Column('jsonb', { default: {} }) trainingCounts: Record<string, number>;
  @Column('jsonb', { default: {} }) evaluations: Record<string, LocalEvaluation>;
  @Column('jsonb', { default: [] }) rounds: any[];
  @Column({ nullable: true }) modelId: string;
  @Column('timestamptz') expiresAt: Date;
  @CreateDateColumn({ type: 'timestamptz' }) createdAt: Date;
  @UpdateDateColumn({ type: 'timestamptz' }) updatedAt: Date;
}
