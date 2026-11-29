import { ResearchWorkspaceGuard } from '../../config/research-access';
import {
  BadRequestException,
  Controller,
  Post,
  Get,
  Param,
  Query,
  Body,
  UseGuards,
  UseInterceptors,
  UploadedFile,
  Req,
  ParseUUIDPipe,
} from '@nestjs/common';
import { FileInterceptor } from '@nestjs/platform-express';
import {
  ApiTags,
  ApiOperation,
  ApiCookieAuth,
  ApiConsumes,
  ApiBody,
  ApiQuery,
} from '@nestjs/swagger';
import { diskStorage } from 'multer';
import { mkdirSync } from 'fs';
import { extname, resolve } from 'path';
import { randomUUID } from 'crypto';
import { DatasetsService } from './datasets.service';
import { JwtAuthGuard } from '../auth/guards/jwt-auth.guard';
import { RolesGuard, Roles } from '../auth/guards/roles.guard';
import { UserRole } from '../users/entities/user.entity';
import { Request } from 'express';

function datasetUploadDir(): string {
  return process.env.DATASET_UPLOAD_DIR || resolve(process.cwd(), '../../data/uploads');
}

@ApiTags('Datasets')
@Controller('datasets')
@UseGuards(JwtAuthGuard, RolesGuard, ResearchWorkspaceGuard)
@ApiCookieAuth()
export class DatasetsController {
  constructor(private readonly datasetsService: DatasetsService) {}

  @Post()
  @Roles(UserRole.RESEARCHER, UserRole.ADMIN)
  @UseInterceptors(
    FileInterceptor('file', {
      storage: diskStorage({
        // Shared with the ML service, which resolves datasets from data/uploads
        destination: (_req, _file, cb) => {
          const dir = datasetUploadDir();
          mkdirSync(dir, { recursive: true });
          cb(null, dir);
        },
        filename: (_req, file, cb) => {
          // Sanitize: use UUID, never trust original filename for storage
          const safeName = `${randomUUID()}${extname(file.originalname)}`;
          cb(null, safeName);
        },
      }),
      limits: { fileSize: 5 * 1024 * 1024 }, // 5 MB
      fileFilter: (_req, file, cb) => {
        if (!file.originalname.match(/\.csv$/i)) {
          return cb(new BadRequestException('Only CSV files are allowed'), false);
        }
        cb(null, true);
      },
    }),
  )
  @ApiOperation({ summary: 'Upload a research dataset (researcher only)' })
  @ApiConsumes('multipart/form-data')
  @ApiBody({
    schema: {
      type: 'object',
      properties: {
        file: { type: 'string', format: 'binary' },
        name: { type: 'string' },
        description: { type: 'string' },
      },
    },
  })
  async upload(
    @UploadedFile() file: Express.Multer.File,
    @Body('name') name: string,
    @Body('description') description: string,
    @Req() req: Request,
  ) {
    if (!file) throw new BadRequestException('Choose a CSV file to upload');
    return this.datasetsService.create(
      file,
      name || file.originalname,
      description || '',
      (req.user as any).id,
      req.user as any,
    );
  }

  @Get()
  @Roles(UserRole.RESEARCHER, UserRole.ADMIN)
  @ApiOperation({ summary: 'List datasets' })
  @ApiQuery({ name: 'page', required: false })
  @ApiQuery({ name: 'limit', required: false })
  async findAll(
    @Query('page') page?: number,
    @Query('limit') limit?: number,
    @Req() req?: Request,
  ) {
    return this.datasetsService.findAll({ page, limit }, req!.user as any);
  }

  @Get(':id')
  @Roles(UserRole.RESEARCHER, UserRole.ADMIN)
  @ApiOperation({ summary: 'Get dataset details' })
  async findOne(@Param('id', ParseUUIDPipe) id: string, @Req() req: Request) {
    return this.datasetsService.findOne(id, req.user as any);
  }

  @Get(':id/validation')
  @Roles(UserRole.RESEARCHER, UserRole.ADMIN)
  @ApiOperation({ summary: 'Get dataset validation results' })
  async getValidation(@Param('id', ParseUUIDPipe) id: string, @Req() req: Request) {
    return this.datasetsService.getValidation(id, req.user as any);
  }
}
